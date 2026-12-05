"""Safety buffer: online orders must leave some units for walk-in customers."""

from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import SessionLocal
from app.models import Inventory, Location

SKU = "NUTRI-001"


def make_outlet(on_hand: int, buffer: int = 0) -> int:
    with SessionLocal() as db:
        loc = Location(name="Gerai Buffer", type="OUTLET", region_code="JKT")
        db.add(loc)
        db.flush()
        db.add(Inventory(sku=SKU, location_id=loc.id, on_hand=on_hand, online_buffer=buffer))
        db.commit()
        return loc.id


def place(client: TestClient, loc: int, qty: int, key: str, channel: str = "D2C"):
    return client.post(
        "/orders", headers={"Idempotency-Key": key},
        json={"channel": channel, "items": [{"sku": SKU, "location_id": loc, "qty": qty}]},
    )


def set_buffer(client: TestClient, loc: int, qty: int):
    return client.post("/admin/inventory/online-buffer", json={"sku": SKU, "location_id": loc, "buffer_qty": qty})


def pos_sale(client: TestClient, loc: int, txn: str, qty: int = 1):
    return client.post("/pos/sync", json={"outlet_id": loc, "transactions": [{
        "client_txn_id": txn, "occurred_at": datetime.now(timezone.utc).isoformat(),
        "items": [{"sku": SKU, "qty": qty}],
    }]}).json()["results"][0]


def test_online_order_cannot_take_buffered_units(client) -> None:
    loc = make_outlet(on_hand=5, buffer=2)
    assert place(client, loc, 3, "k1").status_code == 201
    over = place(client, loc, 1, "k2")
    assert over.status_code == 409
    assert over.json()["error"] == "OUT_OF_STOCK"


def test_marketplace_also_respects_buffer(client) -> None:
    loc = make_outlet(on_hand=2, buffer=2)
    assert place(client, loc, 1, "k1", "MARKETPLACE").status_code == 409


def test_cashier_can_sell_buffered_units_without_conflict(client) -> None:
    loc = make_outlet(on_hand=5, buffer=2)
    assert place(client, loc, 3, "k1").status_code == 201
    first = pos_sale(client, loc, "txn-00000001")
    second = pos_sale(client, loc, "txn-00000002")
    assert (first["status"], second["status"]) == ("APPLIED", "APPLIED")  # no order lost


def test_set_buffer_is_idempotent_and_listed(client) -> None:
    loc = make_outlet(on_hand=5)
    assert set_buffer(client, loc, 2).json()["previous_buffer"] == 0
    again = set_buffer(client, loc, 2).json()
    assert (again["previous_buffer"], again["online_buffer"]) == (2, 2)
    row = client.get("/inventory", params={"location_id": loc}).json()["items"][0]
    assert (row["available"], row["online_buffer"], row["sellable_online"]) == (5, 2, 3)


def test_buffer_larger_than_stock_clamps_sellable_to_zero(client) -> None:
    loc = make_outlet(on_hand=1)
    set_buffer(client, loc, 4)
    row = client.get("/inventory", params={"location_id": loc}).json()["items"][0]
    assert row["sellable_online"] == 0
    assert place(client, loc, 1, "k1").status_code == 409


def test_negative_buffer_and_unknown_inventory_rejected(client) -> None:
    loc = make_outlet(on_hand=1)
    assert set_buffer(client, loc, -1).status_code == 422
    assert set_buffer(client, 99999, 1).status_code == 404


def test_lowering_buffer_restores_waiting_d2c_order(client) -> None:
    """Cashier takes the last unit from a D2C order, then the buffer is lowered."""
    loc = make_outlet(on_hand=2)
    assert place(client, loc, 2, "k1").status_code == 201
    assert pos_sale(client, loc, "txn-00000003", qty=2)["status"] == "CONFLICT"
    with SessionLocal() as db:
        inv = db.scalars(select(Inventory).where(Inventory.location_id == loc)).one()
        inv.on_hand = 4  # stock arrives
        db.commit()
    set_buffer(client, loc, 3)  # raise: nothing restored
    lowered = set_buffer(client, loc, 0).json()
    assert len(lowered["restored_order_ids"]) == 1
