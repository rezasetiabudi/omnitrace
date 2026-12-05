"""Shared helpers for read-only list queries."""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session


@dataclass(frozen=True)
class PageParams:
    limit: int = 20
    offset: int = 0


def paginate(
    db: Session, stmt: Select, page: PageParams, scalars: bool = False
) -> tuple[list[Any], int]:
    """Return (rows, total) for one page.

    total comes from the SAME filtered statement (ORDER BY dropped), so the
    count can never disagree with the filters applied to the rows.
    """
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    paged = stmt.limit(page.limit).offset(page.offset)
    rows = list(db.scalars(paged)) if scalars else list(db.execute(paged))
    return rows, total


def page_dict(items: list[Any], total: int, page: PageParams) -> dict:
    return {"items": items, "total": total, "limit": page.limit, "offset": page.offset}


def as_utc(value: datetime | None) -> datetime | None:
    """Naive datetimes from the UI are read as UTC, never as server-local time."""
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value
