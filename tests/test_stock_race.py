"""Stock concurrency tests. Every thread uses its own session/connection."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.errors import OutOfStock
from app.models import Inventory, Location, Order
from app.stock import service
from app.stock.service import ItemRequest

SKU = "NUTRI-001"


@pytest.fixture
def stock10() -> int:
    """One location with 10 units of physical stock. Returns location_id."""
    with SessionLocal() as db:
        loc = Location(name="Gudang Pusat", type="WAREHOUSE", region_code="JKT")
        db.add(loc)
        db.flush()
        db.add(Inventory(sku=SKU, location_id=loc.id, on_hand=10))
        db.commit()
        return loc.id


def read_inventory(location_id: int, sku: str = SKU) -> Inventory:
    with SessionLocal() as db:
        return db.scalars(
            select(Inventory).where(
                Inventory.location_id == location_id, Inventory.sku == sku
            )
        ).one()


def place_order(key: str, location_id: int, qty: int = 1) -> str:
    with SessionLocal() as db:  # new session per thread
        try:
            service.create_order(
                db, key, "MARKETPLACE", [ItemRequest(SKU, location_id, qty)]
            )
            return "ok"
        except OutOfStock:
            return "out_of_stock"


def test_50_buyers_for_10_units(stock10: int) -> None:
    with ThreadPoolExecutor(max_workers=50) as pool:
        results = list(
            pool.map(lambda n: place_order(f"k-{n}", stock10), range(50))
        )

    inv = read_inventory(stock10)
    assert results.count("ok") == 10
    assert results.count("out_of_stock") == 40
    assert inv.reserved == 10
    assert inv.on_hand - inv.reserved - inv.quarantine == 0


def test_same_idempotency_key_20x_parallel(stock10: int) -> None:
    with ThreadPoolExecutor(max_workers=20) as pool:
        results = list(pool.map(lambda _: place_order("same-key", stock10), range(20)))

    with SessionLocal() as db:
        orders = db.scalars(select(Order)).all()
    assert results.count("ok") == 20  # everyone gets the same success answer
    assert len(orders) == 1
    assert read_inventory(stock10).reserved == 1


def test_cancel_restores_atp_and_second_cancel_is_rejected(stock10: int) -> None:
    with SessionLocal() as db:
        order, _ = service.create_order(
            db, "c-1", "D2C", [ItemRequest(SKU, stock10, 4)]
        )
    assert read_inventory(stock10).reserved == 4

    with SessionLocal() as db:
        service.transition_order(db, order.id, "CANCELLED")
    assert read_inventory(stock10).reserved == 0

    with SessionLocal() as db, pytest.raises(Exception):
        service.transition_order(db, order.id, "CANCELLED")
    assert read_inventory(stock10).reserved == 0  # not negative / not released twice


def test_parallel_double_cancel_releases_once(stock10: int) -> None:
    with SessionLocal() as db:
        order, _ = service.create_order(
            db, "c-2", "D2C", [ItemRequest(SKU, stock10, 4)]
        )

    def cancel(_: int) -> str:
        with SessionLocal() as db:
            try:
                service.transition_order(db, order.id, "CANCELLED")
                return "ok"
            except Exception:
                return "rejected"

    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(cancel, range(10)))

    assert results.count("ok") == 1
    assert read_inventory(stock10).reserved == 0


def test_expired_order_releases_reservation(stock10: int) -> None:
    with SessionLocal() as db:
        service.create_order(db, "e-1", "D2C", [ItemRequest(SKU, stock10, 3)])
    assert read_inventory(stock10).reserved == 3

    with SessionLocal() as db:
        later = datetime.now(timezone.utc) + timedelta(hours=1)
        assert service.expire_stale_orders(db, now=later) == 1

    assert read_inventory(stock10).reserved == 0
    with SessionLocal() as db:
        assert db.scalars(select(Order.status)).one() == "EXPIRED"


def test_multi_item_order_is_all_or_nothing(stock10: int) -> None:
    with SessionLocal() as db:
        db.add(Inventory(sku="OTHER", location_id=stock10, on_hand=0))
        db.commit()

    with SessionLocal() as db, pytest.raises(OutOfStock):
        service.create_order(
            db,
            "m-1",
            "D2C",
            [ItemRequest(SKU, stock10, 2), ItemRequest("OTHER", stock10, 1)],
        )

    assert read_inventory(stock10).reserved == 0  # the first item is cancelled too
    with SessionLocal() as db:
        assert db.scalars(select(Order)).all() == []


def test_fulfill_reduces_on_hand_and_reserved(stock10: int) -> None:
    with SessionLocal() as db:
        order, _ = service.create_order(
            db, "f-1", "D2C", [ItemRequest(SKU, stock10, 2)]
        )
    for status in ("PAID", "ALLOCATED", "FULFILLED"):
        with SessionLocal() as db:
            service.transition_order(db, order.id, status)

    inv = read_inventory(stock10)
    assert (inv.on_hand, inv.reserved) == (8, 0)
