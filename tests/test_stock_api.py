"""HTTP-level stock tests: quarantine, order state machine, DB backstop."""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from app.db import SessionLocal
from app.models import Inventory, Location, Order

SKU = "NUTRI-001"


def make_location(on_hand: int) -> int:
    with SessionLocal() as db:
        loc = Location(name="Gudang", type="WAREHOUSE", region_code="JKT")
        db.add(loc)
        db.flush()
        db.add(Inventory(sku=SKU, location_id=loc.id, on_hand=on_hand))
        db.commit()
        return loc.id


def place(client: TestClient, loc: int, qty: int, key: str):
    return client.post(
        "/orders",
        headers={"Idempotency-Key": key},
        json={"channel": "D2C", "items": [{"sku": SKU, "location_id": loc, "qty": qty}]},
    )


def atp(client: TestClient, loc: int) -> int:
    rows = client.get(f"/stock/{SKU}").json()["locations"]
    return next(r["atp"] for r in rows if r["location_id"] == loc)


@pytest.fixture
def loc() -> int:
    return make_location(on_hand=10)


# --- stock read ---------------------------------------------------------

def test_stock_unknown_sku_is_404(client: TestClient) -> None:
    resp = client.get("/stock/NOPE")
    assert resp.status_code == 404
    assert resp.json()["error"] == "NOT_FOUND"


def test_stock_shows_atp_breakdown(client: TestClient, loc: int) -> None:
    place(client, loc, 3, "k1")
    client.post("/admin/quarantine", json={"sku": SKU, "location_id": loc, "qty": 2})
    data = client.get(f"/stock/{SKU}").json()
    row = data["locations"][0]
    assert (row["on_hand"], row["reserved"], row["quarantine"], row["atp"]) == (10, 3, 2, 5)
    assert data["atp_total"] == 5


# --- quarantine ---------------------------------------------------------

def test_quarantine_reduces_atp_and_release_restores_it(client: TestClient, loc: int) -> None:
    assert client.post("/admin/quarantine", json={"sku": SKU, "location_id": loc, "qty": 4}).status_code == 200
    assert atp(client, loc) == 6
    assert client.post("/admin/release-quarantine", json={"sku": SKU, "location_id": loc, "qty": 4}).status_code == 200
    assert atp(client, loc) == 10


def test_quarantined_stock_cannot_be_sold(client: TestClient, loc: int) -> None:
    client.post("/admin/quarantine", json={"sku": SKU, "location_id": loc, "qty": 8})
    assert place(client, loc, 3, "k1").status_code == 409  # only 2 available
    assert place(client, loc, 2, "k2").status_code == 201


def test_cannot_quarantine_stock_already_reserved(client: TestClient, loc: int) -> None:
    place(client, loc, 8, "k1")  # ATP = 2
    resp = client.post("/admin/quarantine", json={"sku": SKU, "location_id": loc, "qty": 3})
    assert resp.status_code == 409
    assert resp.json()["error"] == "OUT_OF_STOCK"
    assert atp(client, loc) == 2


def test_cannot_release_more_than_quarantined(client: TestClient, loc: int) -> None:
    client.post("/admin/quarantine", json={"sku": SKU, "location_id": loc, "qty": 2})
    resp = client.post("/admin/release-quarantine", json={"sku": SKU, "location_id": loc, "qty": 5})
    assert resp.status_code == 409
    assert atp(client, loc) == 8


def test_quarantine_rejects_non_positive_qty(client: TestClient, loc: int) -> None:
    assert client.post("/admin/quarantine", json={"sku": SKU, "location_id": loc, "qty": 0}).status_code == 422


# --- order idempotency & lifecycle over HTTP ----------------------------

def test_order_requires_idempotency_key(client: TestClient, loc: int) -> None:
    resp = client.post("/orders", json={"channel": "D2C", "items": [{"sku": SKU, "location_id": loc, "qty": 1}]})
    assert resp.status_code == 422


def test_order_replay_returns_same_order_with_200(client: TestClient, loc: int) -> None:
    first, again = place(client, loc, 2, "same"), place(client, loc, 2, "same")
    assert (first.status_code, again.status_code) == (201, 200)
    assert first.json()["id"] == again.json()["id"]
    assert atp(client, loc) == 8  # reserved once


def test_out_of_stock_order_leaves_no_trace(client: TestClient, loc: int) -> None:
    resp = place(client, loc, 11, "big")
    assert resp.status_code == 409
    assert resp.json()["error"] == "OUT_OF_STOCK"
    with SessionLocal() as db:
        assert db.scalars(select(Order)).all() == []
    assert place(client, loc, 10, "big").status_code == 201  # same key may retry later


def test_full_lifecycle_pay_allocate_fulfill(client: TestClient, loc: int) -> None:
    oid = place(client, loc, 4, "k1").json()["id"]
    for action, status in (("pay", "PAID"), ("allocate", "ALLOCATED"), ("fulfill", "FULFILLED")):
        assert client.post(f"/orders/{oid}/{action}").json()["status"] == status
    row = client.get(f"/stock/{SKU}").json()["locations"][0]
    assert (row["on_hand"], row["reserved"]) == (6, 0)


@pytest.mark.parametrize(
    "path",
    [
        ["allocate"],  # CREATED -> ALLOCATED skips PAID
        ["fulfill"],  # CREATED -> FULFILLED
        ["pay", "fulfill"],  # PAID -> FULFILLED skips ALLOCATED
        ["pay", "allocate", "fulfill", "cancel"],  # FULFILLED is final
        ["cancel", "pay"],  # CANCELLED is final
    ],
)
def test_illegal_order_transitions_rejected(client: TestClient, loc: int, path: list[str]) -> None:
    oid = place(client, loc, 1, "k1").json()["id"]
    for action in path[:-1]:
        assert client.post(f"/orders/{oid}/{action}").status_code == 200
    resp = client.post(f"/orders/{oid}/{path[-1]}")
    assert resp.status_code == 409
    assert resp.json()["error"] == "INVALID_TRANSITION"


def test_cancel_after_allocated_releases_stock(client: TestClient, loc: int) -> None:
    oid = place(client, loc, 5, "k1").json()["id"]
    client.post(f"/orders/{oid}/pay")
    client.post(f"/orders/{oid}/allocate")
    assert client.post(f"/orders/{oid}/cancel").json()["status"] == "CANCELLED"
    assert atp(client, loc) == 10


def test_cannot_pay_after_expiry(client: TestClient, loc: int) -> None:
    oid = place(client, loc, 2, "k1").json()["id"]
    with SessionLocal() as db:
        db.execute(update(Order).values(expires_at=datetime.now(timezone.utc) - timedelta(minutes=1)))
        db.commit()
    resp = client.post(f"/orders/{oid}/pay")
    assert resp.status_code == 409
    assert resp.json()["error"] == "ORDER_EXPIRED"
    # The stock is still held until the expiry job runs, then released.
    assert atp(client, loc) == 8
    assert client.post("/admin/expire-stale-orders").json() == {"expired": 1}
    assert atp(client, loc) == 10


def test_expiry_job_never_touches_paid_orders(client: TestClient, loc: int) -> None:
    oid = place(client, loc, 2, "k1").json()["id"]
    client.post(f"/orders/{oid}/pay")
    with SessionLocal() as db:
        db.execute(update(Order).values(expires_at=datetime.now(timezone.utc) - timedelta(hours=1)))
        db.commit()
    assert client.post("/admin/expire-stale-orders").json() == {"expired": 0}
    assert client.get(f"/orders/{oid}").json()["status"] == "PAID"
    assert atp(client, loc) == 8


def test_unknown_order_is_404(client: TestClient) -> None:
    assert client.get("/orders/999").status_code == 404
    assert client.post("/orders/999/cancel").status_code == 404


# --- database is the last line of defence ------------------------------

@pytest.mark.parametrize(
    "values",
    [
        {"reserved": 11},  # reserved > on_hand
        {"on_hand": -1},
        {"quarantine": 11},
        {"reserved": 6, "quarantine": 6},  # together exceed on_hand
    ],
)
def test_db_check_constraints_reject_impossible_stock(loc: int, values: dict) -> None:
    with SessionLocal() as db, pytest.raises(IntegrityError):
        db.execute(update(Inventory).where(Inventory.location_id == loc).values(**values))
        db.commit()
