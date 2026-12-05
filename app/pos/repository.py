from datetime import datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import Location, Order, PosTransaction
from app.query_utils import PageParams, paginate


def get_outlet(db: Session, outlet_id: int) -> Location | None:
    outlet = db.get(Location, outlet_id)
    return outlet if outlet and outlet.type == "OUTLET" else None


def insert_txn_if_new(
    db: Session,
    client_txn_id: str,
    outlet_id: int,
    items: list[dict[str, Any]],
    occurred_at: datetime,
) -> int | None:
    """None = client_txn_id was already processed (DUPLICATE).

    UNIQUE + ON CONFLICT DO NOTHING: if two syncs carrying the same transaction
    arrive together, the second waits for the first to commit and then gets None.
    """
    stmt = (
        insert(PosTransaction)
        .values(
            client_txn_id=client_txn_id,
            outlet_id=outlet_id,
            items=items,
            occurred_at=occurred_at,
        )
        .on_conflict_do_nothing(index_elements=["client_txn_id"])
        .returning(PosTransaction.id)
    )
    return db.execute(stmt).scalar_one_or_none()


def mark_conflict(db: Session, txn_id: int, note: str) -> None:
    db.execute(
        update(PosTransaction)
        .where(PosTransaction.id == txn_id)
        .values(conflict_flag=True, conflict_note=note[:500])
    )


def get_transaction(db: Session, txn_id: int, for_update: bool = False) -> PosTransaction | None:
    stmt = select(PosTransaction).where(PosTransaction.id == txn_id)
    if for_update:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    return db.scalars(stmt).first()


def orders_with_note(db: Session, note: str) -> list[Order]:
    stmt = select(Order).where(Order.note == note).order_by(Order.id)
    return list(db.scalars(stmt))


def search_transactions(
    db: Session,
    page: PageParams,
    outlet_id: int | None,
    conflict_flag: bool | None,
    occurred_from,
    occurred_to,
    resolved: bool | None = None,
):
    stmt = select(
        PosTransaction.id.label("id"),
        PosTransaction.client_txn_id.label("client_txn_id"),
        PosTransaction.outlet_id.label("outlet_id"),
        Location.name.label("outlet_name"),
        PosTransaction.items.label("items"),
        PosTransaction.occurred_at.label("occurred_at"),
        PosTransaction.synced_at.label("synced_at"),
        PosTransaction.conflict_flag.label("conflict_flag"),
        PosTransaction.conflict_note.label("conflict_note"),
        PosTransaction.resolved_at.label("resolved_at"),
        PosTransaction.resolution_note.label("resolution_note"),
    ).join(Location, Location.id == PosTransaction.outlet_id)
    if outlet_id is not None:
        stmt = stmt.where(PosTransaction.outlet_id == outlet_id)
    if conflict_flag is not None:
        stmt = stmt.where(PosTransaction.conflict_flag.is_(conflict_flag))
    if resolved is not None:
        stmt = stmt.where(PosTransaction.resolved_at.is_not(None) if resolved else PosTransaction.resolved_at.is_(None))
    if occurred_from is not None:
        stmt = stmt.where(PosTransaction.occurred_at >= occurred_from)
    if occurred_to is not None:
        stmt = stmt.where(PosTransaction.occurred_at <= occurred_to)
    return paginate(db, stmt.order_by(PosTransaction.occurred_at.desc(), PosTransaction.id.desc()), page)
