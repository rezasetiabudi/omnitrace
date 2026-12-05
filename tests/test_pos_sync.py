import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db import SessionLocal
from app.models import Distributor, Inventory, Location, Order, PosTransaction, SerialUnit
from app.serial.signing import sign
from app.stock import service as stock_service

SKU = "NUTRI-001"
NOW = datetime(2026, 12, 5, 10, 0, tzinfo=timezone.utc).isoformat()


def txn(items: list[dict], txn_id: str | None = None) -> dict:
    return {
        "client_txn_id": txn_id or str(uuid.uuid4()),
        "occurred_at": NOW,
        "items": items,
    }


def sync(client: TestClient, outlet_id: int, *txns: dict) -> list[dict]:
    resp = client.post("/pos/sync", json={"outlet_id": outlet_id, "transactions": list(txns)})
    assert resp.status_code == 200, resp.text
    return resp.json()["results"]


def inv(outlet_id: int, sku: str = SKU) -> Inventory:
    with SessionLocal() as db:
        return db.scalars(
            select(Inventory).where(Inventory.location_id == outlet_id, Inventory.sku == sku)
        ).one()


def make_outlet(on_hand: int, region: str = "JKT") -> int:
    with SessionLocal() as db:
        loc = Location(name="Gerai Resmi", type="OUTLET", region_code=region)
        db.add(loc)
        db.flush()
        db.add(Inventory(sku=SKU, location_id=loc.id, on_hand=on_hand))
        db.commit()
        return loc.id


@pytest.fixture
def outlet() -> int:
    return make_outlet(on_hand=10)


def test_sync_same_batch_twice_deducts_once(client, outlet) -> None:
    batch = [txn([{"sku": SKU, "qty": 2}]), txn([{"sku": SKU, "qty": 3}])]
    first = sync(client, outlet, *batch)
    second = sync(client, outlet, *batch)

    assert [r["status"] for r in first] == ["APPLIED", "APPLIED"]
    assert [r["status"] for r in second] == ["DUPLICATE", "DUPLICATE"]
    assert inv(outlet).on_hand == 5  # 10 - 2 - 3, not 10 - 10
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(PosTransaction)) == 2


def test_same_txn_sent_in_parallel_is_applied_once(client, outlet) -> None:
    body = txn([{"sku": SKU, "qty": 1}], txn_id="parallel-txn-0001")

    def send(_: int) -> str:
        return client.post("/pos/sync", json={"outlet_id": outlet, "transactions": [body]}).json()["results"][0]["status"]

    with ThreadPoolExecutor(max_workers=10) as pool:
        statuses = list(pool.map(send, range(10)))

    assert statuses.count("APPLIED") == 1
    assert statuses.count("DUPLICATE") == 9
    assert inv(outlet).on_hand == 9


def test_split_brain_cashier_wins_online_order_compensated(client) -> None:
    outlet = make_outlet(on_hand=1)
    # The server thinks stock is still there: the online order reserves the last unit.
    online = client.post(
        "/orders",
        headers={"Idempotency-Key": "web-1"},
        json={"channel": "D2C", "items": [{"sku": SKU, "location_id": outlet, "qty": 1}]},
    )
    assert online.status_code == 201
    order_id = online.json()["id"]
    client.post(f"/orders/{order_id}/pay")
    assert inv(outlet).reserved == 1

    # The offline cashier had actually already sold that unit.
    result = sync(client, outlet, txn([{"sku": SKU, "qty": 1}]))[0]

    assert result["status"] == "CONFLICT"
    after = inv(outlet)
    assert (after.on_hand, after.reserved) == (0, 0)  # not negative
    assert client.get(f"/orders/{order_id}").json()["status"] == "NEEDS_COMPENSATION"
    pending = client.get("/admin/orders/needs-compensation").json()
    assert [o["id"] for o in pending] == [order_id]
    with SessionLocal() as db:
        flagged = db.scalars(select(PosTransaction)).one()
        assert flagged.conflict_flag is True
        assert str(order_id) in flagged.conflict_note


def test_unpaid_order_is_sacrificed_before_paid_order(client) -> None:
    outlet = make_outlet(on_hand=2)
    paid = client.post("/orders", headers={"Idempotency-Key": "a"}, json={"channel": "D2C", "items": [{"sku": SKU, "location_id": outlet, "qty": 1}]}).json()["id"]
    client.post(f"/orders/{paid}/pay")
    unpaid = client.post("/orders", headers={"Idempotency-Key": "b"}, json={"channel": "D2C", "items": [{"sku": SKU, "location_id": outlet, "qty": 1}]}).json()["id"]

    sync(client, outlet, txn([{"sku": SKU, "qty": 1}]))  # ATP = 0 -> someone loses

    assert client.get(f"/orders/{unpaid}").json()["status"] == "NEEDS_COMPENSATION"
    assert client.get(f"/orders/{paid}").json()["status"] == "PAID"
    assert (inv(outlet).on_hand, inv(outlet).reserved) == (1, 1)


def test_sale_with_free_stock_does_not_touch_online_orders(client, outlet) -> None:
    order_id = client.post("/orders", headers={"Idempotency-Key": "x"}, json={"channel": "D2C", "items": [{"sku": SKU, "location_id": outlet, "qty": 4}]}).json()["id"]
    result = sync(client, outlet, txn([{"sku": SKU, "qty": 6}]))[0]  # ATP = 6, exactly enough

    assert result["status"] == "APPLIED"
    assert client.get(f"/orders/{order_id}").json()["status"] == "CREATED"
    assert (inv(outlet).on_hand, inv(outlet).reserved) == (4, 4)


def test_system_stock_lower_than_sold_is_never_rejected(client) -> None:
    outlet = make_outlet(on_hand=1)
    result = sync(client, outlet, txn([{"sku": SKU, "qty": 3}]))[0]  # system stock was miscounted

    assert result["status"] == "CONFLICT"
    assert inv(outlet).on_hand == 0  # clamped at 0, not -2
    with SessionLocal() as db:
        assert db.scalars(select(PosTransaction)).one().conflict_flag is True


def test_cancelling_compensated_order_does_not_release_stock_twice(client) -> None:
    outlet = make_outlet(on_hand=1)
    order_id = client.post("/orders", headers={"Idempotency-Key": "w"}, json={"channel": "D2C", "items": [{"sku": SKU, "location_id": outlet, "qty": 1}]}).json()["id"]
    sync(client, outlet, txn([{"sku": SKU, "qty": 1}]))

    assert client.post(f"/orders/{order_id}/cancel").json()["status"] == "CANCELLED"
    assert (inv(outlet).on_hand, inv(outlet).reserved) == (0, 0)  # reserved must not become -1


def test_failure_rolls_back_only_that_transaction(client, outlet, monkeypatch) -> None:
    real = stock_service.record_physical_sale

    def flaky(db, sku, location_id, qty, reason):
        if sku == "ZZZ-BROKEN":
            raise RuntimeError("boom")
        return real(db, sku, location_id, qty, reason)

    monkeypatch.setattr(stock_service, "record_physical_sale", flaky)
    bad_id = "bad-txn-00000001"
    results = sync(
        client, outlet,
        txn([{"sku": SKU, "qty": 1}, {"sku": "ZZZ-BROKEN", "qty": 1}], txn_id=bad_id),  # SKU order: NUTRI-001 is already deducted, then ZZZ-BROKEN blows up
        txn([{"sku": SKU, "qty": 2}]),
    )

    assert [r["status"] for r in results] == ["FAILED", "APPLIED"]
    assert inv(outlet).on_hand == 8  # the NUTRI-001 deduction in the failed transaction is rolled back too
    with SessionLocal() as db:
        ids = list(db.scalars(select(PosTransaction.client_txn_id)))
    assert bad_id not in ids  # safe to resend

    monkeypatch.setattr(stock_service, "record_physical_sale", real)
    assert sync(client, outlet, txn([{"sku": SKU, "qty": 1}], txn_id=bad_id))[0]["status"] == "APPLIED"


def test_serial_scanned_at_checkout_becomes_sold(client, outlet) -> None:
    with SessionLocal() as db:
        dist = Distributor(name="D", region_code="JKT")
        db.add(dist)
        db.commit()
        dist_id = dist.id
    client.post("/batches", json={"id": "B1", "sku": SKU, "mfg_location": "Cikarang"})
    client.post("/batches/B1/generate", json={"pallets": 1, "cartons_per_pallet": 1, "units_per_carton": 2})
    code = "B1-P001-C001-U0001"
    client.post("/scan", json={"qr": sign(code), "source": "WAREHOUSE", "target_status": "IN_WAREHOUSE"})
    client.post("/scan", json={"qr": sign(code), "source": "DISTRIBUTOR", "target_status": "DISTRIBUTED", "distributor_id": dist_id})

    first = sync(client, outlet, txn([{"sku": SKU, "serial_qr": sign(code)}]))[0]
    assert first["status"] == "APPLIED"
    with SessionLocal() as db:
        assert db.get(SerialUnit, code).status == "SOLD"

    # The same serial sold again in another transaction: recorded, but flagged.
    again = sync(client, outlet, txn([{"sku": SKU, "serial_qr": sign(code)}]))[0]
    assert again["status"] == "CONFLICT"
    assert "SOLD -> SOLD" in again["notes"][0]
    assert inv(outlet).on_hand == 8  # the physical sale still reduces stock


def test_forged_serial_at_checkout_flagged_not_rejected(client, outlet) -> None:
    result = sync(client, outlet, txn([{"sku": SKU, "serial_qr": "B1-P001-C001-U0001.0000000000000000"}]))[0]
    assert result["status"] == "CONFLICT"
    assert "tidak valid" in result["notes"][0]
    assert inv(outlet).on_hand == 9


def test_unknown_outlet_is_404(client) -> None:
    resp = client.post("/pos/sync", json={"outlet_id": 999, "transactions": [txn([{"sku": SKU}])]})
    assert resp.status_code == 404
