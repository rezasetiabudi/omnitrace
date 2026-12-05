from datetime import datetime
from typing import Any

from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import Location, PosTransaction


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
