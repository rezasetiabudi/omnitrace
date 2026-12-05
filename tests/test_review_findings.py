"""Regression tests for problems found in the skeptical code review (D-24)."""

import logging
import sys
import threading
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.db import SessionLocal
from app.models import Batch, Inventory, LoyaltyClaim, SerialUnit, StockAdjustment
from app.serial.signing import sign
from app.stock import repository as stock_repo
from app.stock import service as stock_service
from tests.test_pos_sync import SKU, inv, make_outlet, sync, txn


# --- 1. lock order: cancelling an order vs. a cashier sale ---------------------


def test_cancel_and_pos_sale_do_not_deadlock(client: TestClient, monkeypatch) -> None:
    """The POS sync locks inventory then orders; a cancel used to lock orders then
    inventory. Opposite order = deadlock. The hooks below park each thread right
    after its first lock so the bad interleaving happens every time, not by luck."""
    outlet = make_outlet(on_hand=2)
    order = client.post(
        "/orders", headers={"Idempotency-Key": str(uuid.uuid4())},
        json={"channel": "D2C", "items": [{"sku": SKU, "location_id": outlet, "qty": 1}]},
    ).json()

    pos_has_inventory, cancel_has_order = threading.Event(), threading.Event()
    real_lock_inventory, real_get_order = stock_repo.lock_inventory, stock_repo.get_order

    def lock_inventory(db, sku, location_id):
        row = real_lock_inventory(db, sku, location_id)
        # The request runs in a worker thread, so the caller is identified by function name.
        if sys._getframe(1).f_code.co_name == "record_physical_sale":
            pos_has_inventory.set()
            cancel_has_order.wait(timeout=2)  # times out when the cancel is correctly queued behind us
        return row

    def get_order(db, order_id, for_update=False):
        row = real_get_order(db, order_id, for_update)
        if for_update and sys._getframe(1).f_code.co_name == "transition_order":
            cancel_has_order.set()
            pos_has_inventory.wait(timeout=2)
        return row

    monkeypatch.setattr(stock_repo, "lock_inventory", lock_inventory)
    monkeypatch.setattr(stock_repo, "get_order", get_order)

    outcome: dict[str, object] = {}

    def run_pos() -> None:
        try:
            outcome["pos"] = sync(client, outlet, txn([{"sku": SKU, "qty": 2}]))[0]["status"]
        except Exception as exc:  # noqa: BLE001 - the test inspects any failure
            outcome["pos"] = exc

    def run_cancel() -> None:
        try:
            outcome["cancel"] = client.post(f"/orders/{order['id']}/cancel").status_code
        except Exception as exc:  # noqa: BLE001
            outcome["cancel"] = exc

    threads = [threading.Thread(target=run_pos, name="pos"), threading.Thread(target=run_cancel, name="cancel")]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)

    assert outcome["cancel"] == 200, outcome
    assert outcome["pos"] in ("APPLIED", "CONFLICT"), outcome
    row = inv(outlet)
    assert (row.on_hand, row.reserved) == (0, 0)


# --- 2. /verify must reject impossible coordinates ---------------------------------


@pytest.mark.parametrize("params", [{"lat": 999, "lng": 0}, {"lat": 0, "lng": 181}, {"lat": -91, "lng": 0}])
def test_verify_rejects_out_of_range_coordinates(client: TestClient, params: dict) -> None:
    resp = client.get(f"/verify/{sign('B-X-P001')}", params=params)
    assert resp.status_code == 422


def test_bad_coordinates_never_become_the_last_known_location(client: TestClient) -> None:
    with SessionLocal() as db:
        db.add(Batch(id="B-X", sku=SKU, mfg_location="Pabrik"))
        db.add(SerialUnit(code="B-X-U1", level="UNIT", batch_id="B-X", status="SOLD"))
        db.commit()
    client.get(f"/verify/{sign('B-X-U1')}", params={"lat": 999, "lng": 999})
    # An honest scan right after must not be accused of impossible travel.
    ok = client.get(f"/verify/{sign('B-X-U1')}", params={"lat": -6.2, "lng": 106.8}).json()
    assert ok["verdict"] == "ASLI", ok


# --- 3. a failed POS transaction is logged, and the response does not leak the error ---


def test_failed_pos_transaction_is_logged_not_leaked(client: TestClient, monkeypatch, caplog) -> None:
    outlet = make_outlet(on_hand=5)

    def boom(*args, **kwargs):
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr(stock_service, "record_physical_sale", boom)
    with caplog.at_level(logging.ERROR):
        result = sync(client, outlet, txn([{"sku": SKU, "qty": 1}]))[0]

    assert result["status"] == "FAILED"
    assert "secret internal detail" not in str(result)
    assert "secret internal detail" in caplog.text  # operators still get the real cause


# --- 4. database backstops that were missing ------------------------------------------


def test_loyalty_points_must_be_positive() -> None:
    with SessionLocal() as db:
        db.add(Batch(id="B-Y", sku=SKU, mfg_location="Pabrik"))
        db.add(SerialUnit(code="B-Y-U1", level="UNIT", batch_id="B-Y", status="SOLD"))
        db.commit()
        db.add(LoyaltyClaim(serial_code="B-Y-U1", account_id="a", points=0))
        with pytest.raises(IntegrityError):
            db.commit()


def test_stock_adjustment_cannot_record_negative_stock() -> None:
    outlet = make_outlet(on_hand=1)
    with SessionLocal() as db:
        db.add(StockAdjustment(sku=SKU, location_id=outlet, previous_on_hand=1, new_on_hand=-1, reason="x"))
        with pytest.raises(IntegrityError):
            db.commit()
