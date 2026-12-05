"""Hologram serialization & state machine business logic. No HTTP."""

from dataclasses import dataclass, replace
from datetime import datetime, timezone

from sqlalchemy import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.errors import (
    BadRequest,
    BadSignature,
    Conflict,
    InvalidTransition,
    NotFound,
)
from app.models import Batch, SerialUnit
from app.query_utils import PageParams, as_utc, page_dict
from app.serial import anomaly
from app.serial import regions
from app.serial import repository as repo
from app.serial import signing

# One direction only: no skipping, no going back.
SERIAL_TRANSITIONS: dict[str, set[str]] = {
    "PRODUCED": {"IN_WAREHOUSE"},
    "IN_WAREHOUSE": {"DISTRIBUTED"},
    "DISTRIBUTED": {"SOLD"},
    "SOLD": {"CLAIMED"},
    "CLAIMED": set(),
}
# Statuses that are already "out of the factory/warehouse": safe for a consumer to scan.
IN_MARKET = {"DISTRIBUTED", "SOLD", "CLAIMED"}


@dataclass(frozen=True)
class ScanInput:
    qr: str
    source: str
    lat: float | None = None
    lng: float | None = None
    region_code: str | None = None
    actor: str | None = None
    scanned_at: datetime | None = None  # operators may sync late; consumers are always 'now'


def _with_server_region(scan: ScanInput) -> ScanInput:
    return replace(
        scan, region_code=regions.effective_region(scan.lat, scan.lng, scan.region_code)
    )


def create_batch(db: Session, batch_id: str, sku: str, mfg_location: str) -> Batch:
    batch = Batch(id=batch_id, sku=sku, mfg_location=mfg_location)
    db.add(batch)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise Conflict(f"Batch {batch_id} sudah ada")
    return batch


def generate_serials(
    db: Session,
    batch_id: str,
    pallets: int,
    cartons_per_pallet: int,
    units_per_carton: int,
) -> dict[str, int]:
    if repo.get_batch(db, batch_id) is None:
        raise NotFound(f"Batch {batch_id} tidak ditemukan")
    if repo.has_serials(db, batch_id):
        raise Conflict(f"Batch {batch_id} sudah punya serial")

    now = datetime.now(timezone.utc)

    def row(code: str, level: str, parent: str | None) -> dict:
        return {
            "code": code, "level": level, "parent_code": parent,
            "batch_id": batch_id, "status": "PRODUCED", "updated_at": now,
        }

    pallet_rows, carton_rows, unit_rows = [], [], []
    for p in range(1, pallets + 1):
        pallet = f"{batch_id}-P{p:03d}"
        pallet_rows.append(row(pallet, "PALLET", None))
        for c in range(1, cartons_per_pallet + 1):
            carton = f"{pallet}-C{c:03d}"
            carton_rows.append(row(carton, "CARTON", pallet))
            for u in range(1, units_per_carton + 1):
                unit_rows.append(row(f"{carton}-U{u:04d}", "UNIT", carton))

    try:
        # Parents first so the parent_code FK is satisfied.
        for rows in (pallet_rows, carton_rows, unit_rows):
            db.execute(insert(SerialUnit), rows)
        db.commit()
    except IntegrityError:
        # Two concurrent generate requests: the code PK prevents duplicate serials.
        db.rollback()
        raise Conflict(f"Batch {batch_id} sudah punya serial")
    return {
        "pallets": len(pallet_rows),
        "cartons": len(carton_rows),
        "units": len(unit_rows),
    }


def qr_for(db: Session, code: str) -> str:
    if repo.get_serial(db, code) is None:
        raise NotFound(f"Serial {code} tidak ditemukan")
    return signing.sign(code)


def transition_serial(
    db: Session,
    scan: ScanInput,
    target_status: str,
    distributor_id: int | None = None,
) -> SerialUnit:
    """Move a serial (and its descendants) to a new status via an operator scan."""
    scan = _with_server_region(scan)
    try:
        code = signing.verify(scan.qr)
    except signing.InvalidSignature as exc:
        raise BadSignature(str(exc))  # does not touch the DB

    if target_status == "DISTRIBUTED":
        if distributor_id is None or repo.get_distributor(db, distributor_id) is None:
            raise BadRequest("DISTRIBUTED wajib menyertakan distributor_id yang valid")

    try:
        # Lock the serial row: two concurrent scans of the same serial take turns.
        unit = repo.get_serial(db, code, for_update=True)
        if unit is None:
            _log(db, scan, code, "UNKNOWN", "Kode valid tapi tidak terdaftar")
            db.commit()
            raise NotFound(f"Serial {code} tidak terdaftar")

        if target_status not in SERIAL_TRANSITIONS[unit.status]:
            reason = f"{unit.status} -> {target_status} tidak diizinkan"
            _log(db, scan, code, "REJECTED", reason)
            db.commit()  # the rejection is still kept as audit evidence
            raise InvalidTransition(reason)

        now = scan.scanned_at or datetime.now(timezone.utc)
        # An anomaly does not reject the transition: the physical goods already
        # changed hands, but the event is flagged SUSPICIOUS for review.
        reasons = anomaly.detect(
            db, unit, scan.lat, scan.lng, scan.region_code, False, now
        )
        children = repo.descendant_codes(db, code)
        if children:
            repo.move_descendants(
                db, children, unit.status, target_status, distributor_id, now
            )
        unit.status = target_status
        unit.updated_at = now
        if distributor_id is not None:
            unit.allocated_distributor_id = distributor_id
        if reasons:
            _log(db, scan, code, "SUSPICIOUS", "; ".join(reasons))
        else:
            _log(db, scan, code, "ACCEPTED", f"-> {target_status}")
        db.commit()
    except (NotFound, InvalidTransition):
        raise
    except Exception:
        db.rollback()
        raise
    return unit


def sell_in_pos(db: Session, scan: ScanInput) -> str | None:
    """Mark a serial SOLD inside the caller's transaction (does NOT commit).

    A cashier sale is a fact, so serial problems do not reject the transaction;
    they are returned as a note for conflict_note. None = clean.
    """
    scan = _with_server_region(scan)
    try:
        code = signing.verify(scan.qr)
    except signing.InvalidSignature:
        return "Serial POS: tanda tangan QR tidak valid (kemungkinan palsu)"

    unit = repo.get_serial(db, code, for_update=True)
    if unit is None:
        _log(db, scan, code, "UNKNOWN", "Kode valid tapi tidak terdaftar")
        return f"Serial {code} tidak terdaftar"
    if "SOLD" not in SERIAL_TRANSITIONS[unit.status]:
        reason = f"{unit.status} -> SOLD tidak diizinkan"
        _log(db, scan, code, "REJECTED", reason)
        return f"Serial {code}: {reason}"

    now = scan.scanned_at or datetime.now(timezone.utc)
    reasons = anomaly.detect(db, unit, scan.lat, scan.lng, scan.region_code, False, now)
    unit.status = "SOLD"
    unit.updated_at = now
    _log(db, scan, code, "SUSPICIOUS" if reasons else "ACCEPTED", "; ".join(reasons) or "-> SOLD")
    return "; ".join(reasons) or None


def verify_for_consumer(db: Session, scan: ScanInput) -> dict[str, str]:
    """Public endpoint: ASLI / MENCURIGAKAN / TIDAK DIKENAL + reason."""
    scan = _with_server_region(scan)
    try:
        code = signing.verify(scan.qr)
    except signing.InvalidSignature:
        return {"verdict": "TIDAK DIKENAL", "reason": "QR tidak memiliki tanda tangan yang sah"}

    unit = repo.get_serial(db, code)
    if unit is None:
        _log(db, scan, code, "UNKNOWN", "Kode valid tapi tidak terdaftar")
        db.commit()
        return {"verdict": "TIDAK DIKENAL", "reason": "Kode tidak terdaftar di sistem"}

    now = datetime.now(timezone.utc)
    reasons = anomaly.detect(
        db, unit, scan.lat, scan.lng, scan.region_code, True, now
    )
    if unit.status not in IN_MARKET:
        reasons.insert(0, f"Produk berstatus {unit.status}, belum dikirim ke pasar")

    if reasons:
        reason = "; ".join(reasons)
        _log(db, scan, code, "SUSPICIOUS", reason)
        db.commit()
        return {"verdict": "MENCURIGAKAN", "reason": reason}

    _log(db, scan, code, "ACCEPTED", f"Status {unit.status}")
    db.commit()
    return {"verdict": "ASLI", "reason": f"Produk terdaftar, status {unit.status}"}


def _log(db: Session, scan: ScanInput, code: str, result: str, reason: str) -> None:
    repo.add_scan_event(
        db,
        serial_code=code,
        lat=scan.lat,
        lng=scan.lng,
        region_code=scan.region_code,
        scanned_at=scan.scanned_at or datetime.now(timezone.utc),
        source=scan.source,
        actor=scan.actor,
        result=result,
        reason=reason,
    )


CHILDREN_LIMIT = 100  # a carton can hold hundreds of units; page them via GET /serials?parent_code=
RECENT_SCANS = 20


def list_batches_page(db: Session, page: PageParams, sku: str | None) -> dict:
    batches, total = repo.search_batches(db, page, sku)
    counts = repo.unit_status_counts(db, [b.id for b in batches])
    items = []
    for b in batches:
        # Every status is always present (zero-filled) so the UI never checks for missing keys.
        serial_counts = {st: counts.get(b.id, {}).get(st, 0) for st in SERIAL_TRANSITIONS}
        items.append({
            "id": b.id, "sku": b.sku, "produced_at": b.produced_at,
            "mfg_location": b.mfg_location, "serial_counts": serial_counts,
        })
    return page_dict(items, total, page)


def list_serials_page(db: Session, page: PageParams, **filters) -> dict:
    units, total = repo.search_serials(db, page, **filters)
    return page_dict(units, total, page)


def list_scan_events_page(db: Session, page: PageParams, scanned_from, scanned_to, **filters) -> dict:
    events, total = repo.search_scan_events(
        db, page, scanned_from=as_utc(scanned_from), scanned_to=as_utc(scanned_to), **filters
    )
    return page_dict(events, total, page)


def get_serial_detail(db: Session, code: str) -> dict:
    unit = repo.get_serial(db, code)
    if unit is None:
        raise NotFound(f"Serial {code} tidak ditemukan")
    children, children_count = repo.direct_children(db, code, CHILDREN_LIMIT)
    distributor = (
        repo.get_distributor(db, unit.allocated_distributor_id)
        if unit.allocated_distributor_id is not None
        else None
    )
    return {
        "unit": unit,
        "distributor": distributor,
        "ancestors": repo.ancestors_root_first(db, code),
        "children": children,
        "children_count": children_count,
        "recent_scans": repo.recent_scan_events(db, code, RECENT_SCANS),
    }
