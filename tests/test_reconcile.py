"""When stock is released (a marketplace order is cancelled/refunded), D2C orders
that lost to a cashier sale are re-reserved automatically."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import SessionLocal
from app.models import Order
from tests.test_pos_sync import SKU, inv, make_outlet, sync, txn


def place(client: TestClient, outlet: int, channel: str, qty: int = 1, pay: bool = True) -> int:
    resp = client.post(
        "/orders", headers={"Idempotency-Key": str(uuid.uuid4())},
        json={"channel": channel, "items": [{"sku": SKU, "location_id": outlet, "qty": qty}]},
    )
    assert resp.status_code == 201, resp.text
    order_id = resp.json()["id"]
    if pay:
        assert client.post(f"/orders/{order_id}/pay").status_code == 200
    return order_id


def status(client: TestClient, order_id: int) -> str:
    return client.get(f"/orders/{order_id}").json()["status"]


def lost_d2c_scenario(client: TestClient, d2c_pay: bool = True) -> tuple[int, int, int]:
    """Outlet has 3. Marketplace (2 units) is older, D2C (1 unit) is newer.
    A cashier sale of 1 unit sacrifices the NEWEST order, which is the D2C one."""
    outlet = make_outlet(on_hand=3)
    marketplace = place(client, outlet, "MARKETPLACE", qty=2)
    d2c = place(client, outlet, "D2C", qty=1, pay=d2c_pay)
    assert sync(client, outlet, txn([{"sku": SKU, "qty": 1}]))[0]["status"] == "CONFLICT"
    assert status(client, d2c) == "NEEDS_COMPENSATION"
    assert status(client, marketplace) == "PAID"
    return outlet, marketplace, d2c


def test_marketplace_cancel_restores_the_lost_d2c_order(client: TestClient) -> None:
    outlet, marketplace, d2c = lost_d2c_scenario(client)
    assert (inv(outlet).on_hand, inv(outlet).reserved) == (2, 2)  # only the marketplace holds stock

    resp = client.post(f"/orders/{marketplace}/cancel")

    assert resp.status_code == 200
    assert resp.json()["restored_order_ids"] == [d2c]
    assert status(client, d2c) == "PAID"  # back to what it was, no new payment needed
    assert (inv(outlet).on_hand, inv(outlet).reserved) == (2, 1)  # the D2C unit is held again


def test_restored_order_goes_back_to_its_previous_status(client: TestClient) -> None:
    outlet, marketplace, d2c = lost_d2c_scenario(client, d2c_pay=False)
    client.post(f"/orders/{marketplace}/cancel")
    assert status(client, d2c) == "CREATED"


def test_not_enough_stock_leaves_the_order_waiting(client: TestClient) -> None:
    outlet = make_outlet(on_hand=2)
    marketplace = place(client, outlet, "MARKETPLACE", qty=1)
    d2c = place(client, outlet, "D2C", qty=1)
    sync(client, outlet, txn([{"sku": SKU, "qty": 2}]))  # both lose
    assert {status(client, marketplace), status(client, d2c)} == {"NEEDS_COMPENSATION"}

    resp = client.post(f"/orders/{marketplace}/cancel")  # refund frees nothing: stock is gone

    assert resp.json()["restored_order_ids"] == []
    assert status(client, d2c) == "NEEDS_COMPENSATION"
    assert inv(outlet).reserved == 0


def test_marketplace_orders_are_never_restored_automatically(client: TestClient) -> None:
    outlet = make_outlet(on_hand=3)
    keeper = place(client, outlet, "D2C", qty=2)
    lost = place(client, outlet, "MARKETPLACE", qty=1)
    sync(client, outlet, txn([{"sku": SKU, "qty": 1}]))
    assert status(client, lost) == "NEEDS_COMPENSATION"

    client.post(f"/orders/{keeper}/cancel")

    assert status(client, lost) == "NEEDS_COMPENSATION"  # the operator may already be refunding it


def test_expired_unpaid_order_is_not_resurrected(client: TestClient) -> None:
    outlet, marketplace, d2c = lost_d2c_scenario(client, d2c_pay=False)
    with SessionLocal() as db:
        db.get(Order, d2c).expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()

    resp = client.post(f"/orders/{marketplace}/cancel")

    assert resp.json()["restored_order_ids"] == []
    assert status(client, d2c) == "NEEDS_COMPENSATION"


def test_multi_item_order_is_restored_all_or_nothing(client: TestClient) -> None:
    outlet = make_outlet(on_hand=3)
    other = make_outlet(on_hand=0)  # second location with NO stock
    marketplace = place(client, outlet, "MARKETPLACE", qty=2)
    # A lost D2C order with two items, one of which can never be satisfied (empty location).
    with SessionLocal() as db:
        from app.models import OrderItem
        order = Order(
            channel="D2C", status="NEEDS_COMPENSATION", status_before_compensation="PAID",
            idempotency_key=str(uuid.uuid4()), expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
        )
        db.add(order)
        db.flush()
        db.add_all([
            OrderItem(order_id=order.id, sku=SKU, location_id=outlet, qty=1),
            OrderItem(order_id=order.id, sku=SKU, location_id=other, qty=1),
        ])
        db.commit()
        order_id = order.id

    client.post(f"/orders/{marketplace}/cancel")

    assert status(client, order_id) == "NEEDS_COMPENSATION"
    assert inv(outlet).reserved == 0  # the first item's reservation was rolled back too


def test_oldest_lost_order_gets_the_stock_first(client: TestClient) -> None:
    outlet = make_outlet(on_hand=4)
    m1 = place(client, outlet, "MARKETPLACE", qty=1)
    place(client, outlet, "MARKETPLACE", qty=1)
    first = place(client, outlet, "D2C", qty=1)
    second = place(client, outlet, "D2C", qty=1)
    sync(client, outlet, txn([{"sku": SKU, "qty": 2}]))  # the two newest (both D2C) are sacrificed
    assert {status(client, first), status(client, second)} == {"NEEDS_COMPENSATION"}

    client.post(f"/orders/{m1}/cancel")  # frees ONE unit: only one of them fits

    assert (status(client, first), status(client, second)) == ("PAID", "NEEDS_COMPENSATION")


def test_restore_is_safe_when_two_cancels_race(client: TestClient) -> None:
    outlet = make_outlet(on_hand=4)
    m1 = place(client, outlet, "MARKETPLACE", qty=1)
    m2 = place(client, outlet, "MARKETPLACE", qty=1)
    d2c = place(client, outlet, "D2C", qty=1)
    sync(client, outlet, txn([{"sku": SKU, "qty": 2}]))  # ATP 1 used, then the newest D2C loses
    assert status(client, d2c) == "NEEDS_COMPENSATION"

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda oid: client.post(f"/orders/{oid}/cancel"), (m1, m2)))

    assert status(client, d2c) == "PAID"  # restored exactly once
    row = inv(outlet)
    assert row.reserved == 1 and row.on_hand == 2
    with SessionLocal() as db:
        assert len(list(db.scalars(select(Order).where(Order.status == "PAID")))) == 1


def test_expire_sweep_also_reconciles(client: TestClient) -> None:
    outlet = make_outlet(on_hand=3)
    # Both unpaid, so the newer D2C order is the first victim of the cashier sale.
    stale = place(client, outlet, "MARKETPLACE", qty=2, pay=False)
    d2c = place(client, outlet, "D2C", qty=1, pay=False)
    sync(client, outlet, txn([{"sku": SKU, "qty": 1}]))
    assert status(client, d2c) == "NEEDS_COMPENSATION"
    with SessionLocal() as db:
        db.get(Order, stale).expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()

    assert client.post("/admin/expire-stale-orders").json()["expired"] == 1
    assert status(client, d2c) == "CREATED"
