"""Read-only master data for UI dropdown filters."""

from sqlalchemy.orm import Session

from app.catalog import repository as repo
from app.models import Distributor, Location


def locations(db: Session, type_: str | None, region_code: str | None) -> list[Location]:
    return repo.list_locations(db, type_, region_code)


def distributors(db: Session, region_code: str | None) -> list[Distributor]:
    return repo.list_distributors(db, region_code)


def skus(db: Session) -> list[str]:
    return repo.list_skus(db)
