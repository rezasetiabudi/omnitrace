from sqlalchemy import select, union
from sqlalchemy.orm import Session

from app.models import Batch, Distributor, Inventory, Location


def list_locations(db: Session, type_: str | None, region_code: str | None) -> list[Location]:
    stmt = select(Location).order_by(Location.id)
    if type_:
        stmt = stmt.where(Location.type == type_)
    if region_code:
        stmt = stmt.where(Location.region_code == region_code)
    return list(db.scalars(stmt))


def list_distributors(db: Session, region_code: str | None) -> list[Distributor]:
    stmt = select(Distributor).order_by(Distributor.id)
    if region_code:
        stmt = stmt.where(Distributor.region_code == region_code)
    return list(db.scalars(stmt))


def list_skus(db: Session) -> list[str]:
    """Distinct SKUs known from stock rows or batches, sorted."""
    known = union(
        select(Inventory.sku.label("sku")), select(Batch.sku.label("sku"))
    ).subquery()
    return list(db.scalars(select(known.c.sku).order_by(known.c.sku)))
