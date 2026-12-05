"""Stock & order data access. Every stock change = one atomic UPDATE.

Pattern: UPDATE ... WHERE <sufficient condition>. In Postgres, two UPDATEs on the same
row run one after the other (row lock), and the second re-evaluates
the WHERE against the latest value. So the "enough stock" condition is checked and changed
in a single step, with no gap between read and write.
"""

from datetime import datetime

from sqlalchemy import case, func, select, text, tuple_, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import Inventory, Location, Order, OrderItem, StockAdjustment
from app.query_utils import PageParams, paginate

AVAILABLE = Inventory.on_hand - Inventory.reserved - Inventory.quarantine
# What an online order may take: ATP minus the shelf buffer.
SELLABLE_ONLINE = AVAILABLE - Inventory.online_buffer
NO_SYNC = {"synchronize_session": False}


def _update_inventory(
    db: Session, sku: str, location_id: int, condition, **values
) -> bool:
    stmt = (
        update(Inventory)
        .where(
            Inventory.sku == sku,
            Inventory.location_id == location_id,
            condition,
        )
        .values(**values)
        .execution_options(**NO_SYNC)
    )
    return db.execute(stmt).rowcount == 1


def list_inventory(db: Session, sku: str) -> list[Inventory]:
    stmt = (
        select(Inventory)
        .where(Inventory.sku == sku)
        .order_by(Inventory.location_id)
    )
    return list(db.scalars(stmt))


def try_reserve(db: Session, sku: str, location_id: int, qty: int) -> bool:
    return _update_inventory(
        db, sku, location_id, SELLABLE_ONLINE >= qty,
        reserved=Inventory.reserved + qty,
    )


def release_reservation(
    db: Session, sku: str, location_id: int, qty: int
) -> bool:
    return _update_inventory(
        db, sku, location_id, Inventory.reserved >= qty,
        reserved=Inventory.reserved - qty,
    )


def consume_reservation(
    db: Session, sku: str, location_id: int, qty: int
) -> bool:
    # Goods leave the warehouse: physical stock and the reservation drop together.
    return _update_inventory(
        db, sku, location_id, Inventory.reserved >= qty,
        on_hand=Inventory.on_hand - qty,
        reserved=Inventory.reserved - qty,
    )


def add_quarantine(db: Session, sku: str, location_id: int, qty: int) -> bool:
    # Only stock that is still available (ATP) may be quarantined;
    # stock already ordered is never silently pulled from a buyer.
    return _update_inventory(
        db, sku, location_id, AVAILABLE >= qty,
        quarantine=Inventory.quarantine + qty,
    )


def remove_quarantine(
    db: Session, sku: str, location_id: int, qty: int
) -> bool:
    return _update_inventory(
        db, sku, location_id, Inventory.quarantine >= qty,
        quarantine=Inventory.quarantine - qty,
    )


def insert_order_if_new(
    db: Session, idempotency_key: str, channel: str, expires_at: datetime
) -> int | None:
    """Return the new order id, or None if the key was already used.

    ON CONFLICT DO NOTHING: a second request with the same key waits for
    the first transaction to finish (unique index), then inserts nothing.
    """
    stmt = (
        insert(Order)
        .values(
            idempotency_key=idempotency_key,
            channel=channel,
            status="CREATED",
            expires_at=expires_at,
        )
        .on_conflict_do_nothing(index_elements=["idempotency_key"])
        .returning(Order.id)
    )
    return db.execute(stmt).scalar_one_or_none()


def add_order_item(
    db: Session, order_id: int, sku: str, location_id: int, qty: int
) -> None:
    db.add(
        OrderItem(
            order_id=order_id, sku=sku, location_id=location_id, qty=qty
        )
    )


def get_order(
    db: Session, order_id: int, for_update: bool = False
) -> Order | None:
    stmt = select(Order).where(Order.id == order_id)
    if for_update:
        stmt = stmt.with_for_update()
    return db.scalars(stmt).first()


def get_order_by_key(db: Session, idempotency_key: str) -> Order | None:
    stmt = select(Order).where(Order.idempotency_key == idempotency_key)
    return db.scalars(stmt).first()


def find_stale_order_ids(db: Session, now: datetime) -> list[int]:
    stmt = select(Order.id).where(
        Order.status == "CREATED", Order.expires_at <= now
    )
    return list(db.scalars(stmt))


def order_item_keys(db: Session, order_id: int) -> list[tuple[str, int]]:
    """(sku, location_id) of an order's items, read WITHOUT loading the Order.

    Items never change after creation, so no lock is needed. The Order entity
    is not loaded here on purpose: a later SELECT FOR UPDATE must see fresh data.
    """
    stmt = select(OrderItem.sku, OrderItem.location_id).where(OrderItem.order_id == order_id)
    return sorted(tuple(row) for row in db.execute(stmt))


def waiting_d2c_order_ids(db: Session, keys: list[tuple[str, int]]) -> list[int]:
    """D2C orders lost to a cashier sale that have an item at one of these (sku, location)."""
    if not keys:
        return []
    stmt = (
        select(Order.id)
        .join(OrderItem, OrderItem.order_id == Order.id)
        .where(
            Order.status == "NEEDS_COMPENSATION",
            Order.channel == "D2C",
            tuple_(OrderItem.sku, OrderItem.location_id).in_(keys),
        )
        .group_by(Order.id, Order.created_at)
        .order_by(Order.created_at, Order.id)
    )
    return list(db.scalars(stmt))


def lock_inventory(db: Session, sku: str, location_id: int) -> Inventory | None:
    stmt = (
        select(Inventory)
        .where(Inventory.sku == sku, Inventory.location_id == location_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return db.scalars(stmt).first()


def set_on_hand(db: Session, inv: Inventory, counted: int) -> None:
    """Set physical stock to a counted value. The caller holds the row lock."""
    db.execute(
        text("UPDATE inventory SET on_hand = :n WHERE id = :id"),
        {"n": counted, "id": inv.id},
    )


def set_online_buffer(db: Session, inv: Inventory, buffer_qty: int) -> None:
    """Set the shelf buffer to a target value. The caller holds the row lock."""
    db.execute(
        text("UPDATE inventory SET online_buffer = :n WHERE id = :id"),
        {"n": buffer_qty, "id": inv.id},
    )


def add_adjustment(
    db: Session, sku: str, location_id: int, previous: int, new: int, reason: str
) -> None:
    db.add(StockAdjustment(
        sku=sku, location_id=location_id, previous_on_hand=previous,
        new_on_hand=new, reason=reason,
    ))


def apply_physical_sale(db: Session, sku: str, location_id: int, qty: int) -> None:
    """Reduce physical stock. The cashier is fact: never rejected because of stock.

    on_hand is clamped at 0 (CHECK forbids negatives), quarantine is clamped so that
    reserved + quarantine <= on_hand still holds. Any remaining reservation
    was already released by the caller (see service.record_physical_sale).
    """
    result = db.execute(
        text(
            """
            UPDATE inventory
            SET on_hand = GREATEST(on_hand - :qty, 0),
                quarantine = LEAST(quarantine, GREATEST(on_hand - :qty, 0) - reserved)
            WHERE sku = :sku AND location_id = :loc
              AND reserved <= GREATEST(on_hand - :qty, 0)
            """
        ),
        {"qty": qty, "sku": sku, "loc": location_id},
    )
    if result.rowcount != 1:
        raise RuntimeError("Stok tidak konsisten setelah pelepasan reservasi")


# Unpaid orders are sacrificed first, then paid ones.
_VICTIM_PRIORITY = case(
    (Order.status == "CREATED", 0),
    (Order.status == "PAID", 1),
    else_=2,
)


def find_reserving_orders(db: Session, sku: str, location_id: int) -> list[Order]:
    stmt = (
        select(Order)
        .join(OrderItem, OrderItem.order_id == Order.id)
        .where(
            OrderItem.sku == sku,
            OrderItem.location_id == location_id,
            Order.status.in_(("CREATED", "PAID", "ALLOCATED")),
        )
        .order_by(_VICTIM_PRIORITY, Order.created_at.desc(), Order.id.desc())
        .with_for_update(of=Order)
    )
    return list(db.scalars(stmt).unique())


def list_orders_by_status(db: Session, status: str) -> list[Order]:
    return list(db.scalars(select(Order).where(Order.status == status).order_by(Order.id)))


def search_inventory(
    db: Session,
    page: PageParams,
    sku: str | None,
    location_id: int | None,
    region_code: str | None,
    low_stock: bool | None,
):
    # AVAILABLE is the same expression the reservation guard and the command
    # center use, so "low stock" cannot drift from what can actually be sold.
    stmt = (
        select(
            Inventory.id.label("id"),
            Inventory.sku.label("sku"),
            Inventory.on_hand.label("on_hand"),
            Inventory.reserved.label("reserved"),
            Inventory.quarantine.label("quarantine"),
            AVAILABLE.label("available"),
            Inventory.online_buffer.label("online_buffer"),
            Inventory.min_stock.label("min_stock"),
            Location.id.label("location_id"),
            Location.name.label("location_name"),
            Location.type.label("location_type"),
            Location.region_code.label("location_region_code"),
        )
        .join(Location, Location.id == Inventory.location_id)
    )
    if sku:
        stmt = stmt.where(Inventory.sku == sku)
    if location_id is not None:
        stmt = stmt.where(Inventory.location_id == location_id)
    if region_code:
        stmt = stmt.where(Location.region_code == region_code)
    if low_stock is True:
        stmt = stmt.where(AVAILABLE < Inventory.min_stock)
    elif low_stock is False:
        stmt = stmt.where(AVAILABLE >= Inventory.min_stock)
    # No timestamp on stock rows: stable business order (sku, location), id as tie-breaker.
    return paginate(db, stmt.order_by(Inventory.sku, Inventory.location_id, Inventory.id), page)


def search_orders(
    db: Session,
    page: PageParams,
    status: str | None,
    channel: str | None,
    created_from,
    created_to,
    sku: str | None,
):
    # One GROUP BY subquery for the per-order aggregates, joined once (no N+1).
    agg = (
        select(
            OrderItem.order_id.label("order_id"),
            func.count().label("item_count"),
            func.sum(OrderItem.qty).label("total_qty"),
        )
        .group_by(OrderItem.order_id)
        .subquery()
    )
    stmt = (
        select(
            Order.id.label("id"),
            Order.channel.label("channel"),
            Order.status.label("status"),
            Order.created_at.label("created_at"),
            Order.expires_at.label("expires_at"),
            Order.note.label("note"),
            func.coalesce(agg.c.item_count, 0).label("item_count"),
            func.coalesce(agg.c.total_qty, 0).label("total_qty"),
        )
        .outerjoin(agg, agg.c.order_id == Order.id)
    )
    if status:
        stmt = stmt.where(Order.status == status)
    if channel:
        stmt = stmt.where(Order.channel == channel)
    if created_from is not None:
        stmt = stmt.where(Order.created_at >= created_from)
    if created_to is not None:
        stmt = stmt.where(Order.created_at <= created_to)
    if sku:
        stmt = stmt.where(
            select(OrderItem.id)
            .where(OrderItem.order_id == Order.id, OrderItem.sku == sku)
            .exists()
        )
    return paginate(db, stmt.order_by(Order.created_at.desc(), Order.id.desc()), page)
