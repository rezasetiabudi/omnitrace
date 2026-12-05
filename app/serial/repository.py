from datetime import datetime

from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from app.models import Batch, Distributor, ScanEvent, SerialUnit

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
