"""What an operator can do about a POS conflict: review it, refund the orders
that lost, and correct the stock count."""

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import SessionLocal
from app.models import Inventory, StockAdjustment
from tests.test_pos_sync import SKU, inv, make_outlet, sync, txn


def conflict_txn_id(client: TestClient, outlet: int, qty: int) -> int:
    """Sell more than the system has: the cashier wins and the txn is flagged."""
    results = sync(client, outlet, txn([{"sku": SKU, "qty": qty}]))
    assert results[0]["status"] == "CONFLICT"
    return client.get("/pos/transactions?conflict_flag=true").json()["items"][0]["id"]


def adjust(client: TestClient, outlet: int, counted: int, reason: str = "stok opname") -> object:
    return client.post(
        "/admin/inventory/adjust",
        json={"sku": SKU, "location_id": outlet, "counted_qty": counted, "reason": reason},
    )


# --- review ------------------------------------------------------------------


def test_resolve_marks_reviewed_and_is_idempotent(client: TestClient) -> None:
    outlet = make_outlet(on_hand=1)
    txn_id = conflict_txn_id(client, outlet, qty=3)

    first = client.post(f"/pos/transactions/{txn_id}/resolve", json={"note": "sudah dihitung ulang"}).json()
    again = client.post(f"/pos/transactions/{txn_id}/resolve", json={"note": "catatan lain"}).json()

    assert first["resolved_at"] is not None
    # The second click must not rewrite who/what/when of the first review.
    assert again == first
    row = client.get("/pos/transactions?conflict_flag=true").json()["items"][0]
    assert row["conflict_flag"] is True  # history is kept
    assert row["resolution_note"] == "sudah dihitung ulang"


def test_review_queue_filter(client: TestClient) -> None:
    outlet = make_outlet(on_hand=1)
    txn_id = conflict_txn_id(client, outlet, qty=3)

    def total(resolved: str) -> int:
        return client.get(f"/pos/transactions?conflict_flag=true&resolved={resolved}").json()["total"]

    assert (total("false"), total("true")) == (1, 0)
    client.post(f"/pos/transactions/{txn_id}/resolve", json={})
    assert (total("false"), total("true")) == (0, 1)


def test_resolve_rejects_clean_and_unknown_transactions(client: TestClient) -> None:
    outlet = make_outlet(on_hand=10)
    sync(client, outlet, txn([{"sku": SKU, "qty": 1}]))
    clean_id = client.get("/pos/transactions").json()["items"][0]["id"]

    assert client.post(f"/pos/transactions/{clean_id}/resolve", json={}).status_code == 400
    assert client.post("/pos/transactions/99999/resolve", json={}).status_code == 404
    assert client.get("/pos/transactions/99999/orders").status_code == 404


def test_concurrent_reviews_keep_the_first_note(client: TestClient) -> None:
    outlet = make_outlet(on_hand=1)
    txn_id = conflict_txn_id(client, outlet, qty=3)

    def review(n: int) -> dict:
        return client.post(f"/pos/transactions/{txn_id}/resolve", json={"note": f"reviewer-{n}"}).json()

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(review, range(8)))

    assert len({r["resolution_note"] for r in results}) == 1  # everyone sees the same winner


# --- compensation from the POS side --------------------------------------------


def test_lost_orders_are_listed_and_refundable_from_the_transaction(client: TestClient) -> None:
    outlet = make_outlet(on_hand=2)
    for key in ("k1", "k2"):
        resp = client.post(
            "/orders", headers={"Idempotency-Key": f"{key}-{uuid.uuid4()}"},
            json={"channel": "D2C", "items": [{"sku": SKU, "location_id": outlet, "qty": 1}]},
        )
        assert resp.status_code in (200, 201), resp.text
    txn_id = conflict_txn_id(client, outlet, qty=2)

    lost = client.get(f"/pos/transactions/{txn_id}/orders").json()
    assert len(lost) == 2 and {o["status"] for o in lost} == {"NEEDS_COMPENSATION"}
    assert lost[0]["items"] == [{"sku": SKU, "location_id": outlet, "qty": 1}]

    for order in lost:
        assert client.post(f"/orders/{order['id']}/cancel").status_code == 200
    assert {o["status"] for o in client.get(f"/pos/transactions/{txn_id}/orders").json()} == {"CANCELLED"}


def test_conflict_without_online_orders_lists_nothing(client: TestClient) -> None:
    outlet = make_outlet(on_hand=1)
    txn_id = conflict_txn_id(client, outlet, qty=3)
    assert client.get(f"/pos/transactions/{txn_id}/orders").json() == []


# --- stock correction ------------------------------------------------------------


def test_adjust_sets_stock_and_writes_an_audit_row(client: TestClient) -> None:
    outlet = make_outlet(on_hand=1)
    conflict_txn_id(client, outlet, qty=3)  # system stock is clamped to 0
    assert inv(outlet).on_hand == 0

    resp = adjust(client, outlet, counted=4, reason="hitung fisik rak depan")
    assert resp.status_code == 200
    assert resp.json() == {"sku": SKU, "location_id": outlet, "previous_on_hand": 0, "on_hand": 4}
    assert inv(outlet).on_hand == 4
    with SessionLocal() as db:
        row = db.scalars(select(StockAdjustment)).one()
        assert (row.previous_on_hand, row.new_on_hand, row.reason) == (0, 4, "hitung fisik rak depan")


def test_adjust_is_idempotent(client: TestClient) -> None:
    outlet = make_outlet(on_hand=10)
    assert adjust(client, outlet, counted=7).status_code == 200
    assert adjust(client, outlet, counted=7).status_code == 200
    assert inv(outlet).on_hand == 7
    with SessionLocal() as db:
        assert len(db.scalars(select(StockAdjustment)).all()) == 1  # the repeat changed nothing


def test_adjust_cannot_go_below_reserved_plus_quarantine(client: TestClient) -> None:
    outlet = make_outlet(on_hand=10)
    client.post(
        "/orders", headers={"Idempotency-Key": str(uuid.uuid4())},
        json={"channel": "D2C", "items": [{"sku": SKU, "location_id": outlet, "qty": 4}]},
    )
    client.post("/admin/quarantine", json={"sku": SKU, "location_id": outlet, "qty": 2})

    resp = adjust(client, outlet, counted=5)  # 4 reserved + 2 quarantine = 6 are spoken for
    assert resp.status_code == 409
    assert inv(outlet).on_hand == 10
    assert adjust(client, outlet, counted=6).status_code == 200


def test_adjust_validation(client: TestClient) -> None:
    outlet = make_outlet(on_hand=10)
    assert adjust(client, outlet, counted=-1).status_code == 422
    assert adjust(client, outlet, counted=5, reason="x").status_code == 422
    assert adjust(client, 99999, counted=5).status_code == 404
    assert inv(outlet).on_hand == 10


def test_concurrent_adjusts_leave_a_consistent_audit_chain(client: TestClient) -> None:
    outlet = make_outlet(on_hand=10)

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda n: adjust(client, outlet, counted=n), (3, 7)))

    with SessionLocal() as db:
        rows = db.scalars(select(StockAdjustment).order_by(StockAdjustment.id)).all()
        assert len(rows) == 2
        # The second adjust started from what the first one left, not from 10.
        assert rows[1].previous_on_hand == rows[0].new_on_hand
        assert db.scalars(select(Inventory.on_hand).where(Inventory.location_id == outlet)).one() == rows[1].new_on_hand
