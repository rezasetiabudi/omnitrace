from datetime import datetime

from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from app.models import Batch, Distributor, ScanEvent, SerialUnit
from app.query_utils import PageParams, paginate

# All descendants of a serial (children, grandchildren, ...) in one query.
DESCENDANTS_SQL = text(
    """
    WITH RECURSIVE tree AS (
        SELECT code FROM serial_units WHERE parent_code = :code
        UNION ALL
        SELECT s.code FROM serial_units s JOIN tree t ON s.parent_code = t.code
    )
    SELECT code FROM tree
    """
)


# Parents of a serial, nearest first (depth 1 = direct parent), in one query.
ANCESTORS_SQL = text(
    """
    WITH RECURSIVE chain AS (
        SELECT code, parent_code, 0 AS depth FROM serial_units WHERE code = :code
        UNION ALL
        SELECT s.code, s.parent_code, c.depth + 1
        FROM serial_units s JOIN chain c ON s.code = c.parent_code
    )
    SELECT code, depth FROM chain WHERE depth > 0 ORDER BY depth
    """
)


def get_batch(db: Session, batch_id: str) -> Batch | None:
    return db.get(Batch, batch_id)


def has_serials(db: Session, batch_id: str) -> bool:
    stmt = select(SerialUnit.code).where(SerialUnit.batch_id == batch_id).limit(1)
    return db.scalars(stmt).first() is not None


def get_serial(
    db: Session, code: str, for_update: bool = False
) -> SerialUnit | None:
    stmt = select(SerialUnit).where(SerialUnit.code == code)
    if for_update:
        stmt = stmt.with_for_update()
    return db.scalars(stmt).first()


def get_distributor(db: Session, distributor_id: int) -> Distributor | None:
    return db.get(Distributor, distributor_id)


def descendant_codes(db: Session, code: str) -> list[str]:
    return list(db.scalars(DESCENDANTS_SQL, {"code": code}))


def move_descendants(
    db: Session,
    codes: list[str],
    from_status: str,
    to_status: str,
    distributor_id: int | None,
    now: datetime,
) -> int:
    """Move children that still have the same status as their parent.

    Children that are already further along (e.g. a unit sold retail from an
    opened carton) are neither pulled back nor forced forward.
    """
    values: dict = {"status": to_status, "updated_at": now}
    if distributor_id is not None:
        values["allocated_distributor_id"] = distributor_id
    stmt = (
        update(SerialUnit)
        .where(SerialUnit.code.in_(codes), SerialUnit.status == from_status)
        .values(**values)
        .execution_options(synchronize_session=False)
    )
    return db.execute(stmt).rowcount


def add_scan_event(db: Session, **fields) -> ScanEvent:
    event = ScanEvent(**fields)
    db.add(event)
    return event


def last_located_scan(
    db: Session, code: str, before: datetime
) -> ScanEvent | None:
    stmt = (
        select(ScanEvent)
        .where(
            ScanEvent.serial_code == code,
            ScanEvent.lat.is_not(None),
            ScanEvent.lng.is_not(None),
            ScanEvent.scanned_at <= before,
        )
        .order_by(ScanEvent.scanned_at.desc())
        .limit(1)
    )
    return db.scalars(stmt).first()


def count_consumer_scans(db: Session, code: str, since: datetime) -> int:
    stmt = (
        select(func.count())
        .select_from(ScanEvent)
        .where(
            ScanEvent.serial_code == code,
            ScanEvent.source == "CONSUMER",
            ScanEvent.scanned_at >= since,
        )
    )
    return db.scalar(stmt) or 0


def list_suspicious_events(db: Session, limit: int) -> list[ScanEvent]:
    stmt = (
        select(ScanEvent)
        .where(ScanEvent.result == "SUSPICIOUS")
        .order_by(ScanEvent.scanned_at.desc())
        .limit(limit)
    )
    return list(db.scalars(stmt))


def leakage_counts(db: Session, distributor_id: int, region_code: str) -> dict:
    """Count a distributor's units (UNIT level): total, already scanned, and leaked."""
    base = select(SerialUnit.code).where(
        SerialUnit.allocated_distributor_id == distributor_id,
        SerialUnit.level == "UNIT",
    )
    allocated = db.scalar(select(func.count()).select_from(base.subquery())) or 0

    scanned_stmt = (
        select(
            func.count(func.distinct(SerialUnit.code)),
            func.count(func.distinct(SerialUnit.code)).filter(
                ScanEvent.region_code != region_code
            ),
        )
        .join(ScanEvent, ScanEvent.serial_code == SerialUnit.code)
        .where(
            SerialUnit.allocated_distributor_id == distributor_id,
            SerialUnit.level == "UNIT",
            ScanEvent.region_code.is_not(None),
        )
    )
    scanned, leaked = db.execute(scanned_stmt).one()
    return {"allocated_units": allocated, "scanned_units": scanned, "leaked_units": leaked}


def list_distributors(db: Session) -> list[Distributor]:
    return list(db.scalars(select(Distributor).order_by(Distributor.id)))


def search_batches(db: Session, page: PageParams, sku: str | None):
    stmt = select(Batch)
    if sku:
        stmt = stmt.where(Batch.sku == sku)
    return paginate(db, stmt.order_by(Batch.produced_at.desc(), Batch.id.desc()), page, scalars=True)


def unit_status_counts(db: Session, batch_ids: list[str]) -> dict[str, dict[str, int]]:
    """{batch_id: {status: count}} for UNIT-level serials, one GROUP BY for the whole page."""
    if not batch_ids:
        return {}
    stmt = (
        select(SerialUnit.batch_id, SerialUnit.status, func.count())
        .where(SerialUnit.level == "UNIT", SerialUnit.batch_id.in_(batch_ids))
        .group_by(SerialUnit.batch_id, SerialUnit.status)
    )
    counts: dict[str, dict[str, int]] = {}
    for batch_id, status, n in db.execute(stmt):
        counts.setdefault(batch_id, {})[status] = n
    return counts


def search_serials(
    db: Session,
    page: PageParams,
    batch_id: str | None,
    status: str | None,
    level: str | None,
    parent_code: str | None,
    allocated_distributor_id: int | None,
    code_prefix: str | None,
):
    stmt = select(SerialUnit)
    if batch_id:
        stmt = stmt.where(SerialUnit.batch_id == batch_id)
    if status:
        stmt = stmt.where(SerialUnit.status == status)
    if level:
        stmt = stmt.where(SerialUnit.level == level)
    if parent_code:
        stmt = stmt.where(SerialUnit.parent_code == parent_code)
    if allocated_distributor_id is not None:
        stmt = stmt.where(SerialUnit.allocated_distributor_id == allocated_distributor_id)
    if code_prefix:
        # autoescape: a literal "%" or "_" typed in the UI must not act as a wildcard.
        stmt = stmt.where(SerialUnit.code.startswith(code_prefix, autoescape=True))
    stmt = stmt.order_by(SerialUnit.updated_at.desc(), SerialUnit.code)
    return paginate(db, stmt, page, scalars=True)


def ancestors_root_first(db: Session, code: str) -> list[SerialUnit]:
    depth_by_code = {row.code: row.depth for row in db.execute(ANCESTORS_SQL, {"code": code})}
    if not depth_by_code:
        return []
    units = db.scalars(select(SerialUnit).where(SerialUnit.code.in_(depth_by_code)))
    return sorted(units, key=lambda u: depth_by_code[u.code], reverse=True)


def direct_children(db: Session, code: str, limit: int) -> tuple[list[SerialUnit], int]:
    base = select(SerialUnit).where(SerialUnit.parent_code == code)
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    children = list(db.scalars(base.order_by(SerialUnit.code).limit(limit)))
    return children, total


def recent_scan_events(db: Session, code: str, limit: int) -> list[ScanEvent]:
    stmt = (
        select(ScanEvent)
        .where(ScanEvent.serial_code == code)
        .order_by(ScanEvent.scanned_at.desc(), ScanEvent.id.desc())
        .limit(limit)
    )
    return list(db.scalars(stmt))


def search_scan_events(
    db: Session,
    page: PageParams,
    serial_code: str | None,
    result: str | None,
    source: str | None,
    region_code: str | None,
    scanned_from,
    scanned_to,
):
    stmt = select(ScanEvent)
    if serial_code:
        stmt = stmt.where(ScanEvent.serial_code == serial_code)
    if result:
        stmt = stmt.where(ScanEvent.result == result)
    if source:
        stmt = stmt.where(ScanEvent.source == source)
    if region_code:
        stmt = stmt.where(ScanEvent.region_code == region_code)
    if scanned_from is not None:
        stmt = stmt.where(ScanEvent.scanned_at >= scanned_from)
    if scanned_to is not None:
        stmt = stmt.where(ScanEvent.scanned_at <= scanned_to)
    return paginate(db, stmt.order_by(ScanEvent.scanned_at.desc(), ScanEvent.id.desc()), page, scalars=True)
