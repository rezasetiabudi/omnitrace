"""Loyalty points: a serial earns points once, only after a real sale.

Why it blocks the shelf-scan fraud: a cashier who scans QR codes on the shelf
cannot claim, because the unit is not SOLD until a POS transaction records it.
"""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.errors import (
    BadSignature,
    ClaimHeld,
    Conflict,
    NotClaimable,
    NotFound,
    RateLimited,
)
from app.loyalty import config as cfg
from app.loyalty import repository as repo
from app.models import HeldClaim, LoyaltyClaim
from app.query_utils import PageParams, page_dict
from app.serial import anomaly, regions, signing
from app.serial import repository as serial_repo


@dataclass(frozen=True)
class ClaimInput:
    qr: str
    account_id: str
    lat: float | None = None
    lng: float | None = None
    region_code: str | None = None


def claim_points(db: Session, claim: ClaimInput) -> tuple[LoyaltyClaim, bool]:
    """Return (claim, created). created=False when the same account retries."""
    claim = replace(
        claim, region_code=regions.effective_region(claim.lat, claim.lng, claim.region_code)
    )
    try:
        code = signing.verify(claim.qr)
    except signing.InvalidSignature as exc:
        raise BadSignature(str(exc))  # does not touch the DB

    now = datetime.now(timezone.utc)

    def log(result: str, reason: str) -> None:
        serial_repo.add_scan_event(
            db, serial_code=code, lat=claim.lat, lng=claim.lng,
            region_code=claim.region_code, scanned_at=now, source="CONSUMER",
            actor=claim.account_id, result=result, reason=reason,
        )

    try:
        # Lock the serial row: concurrent claims of one serial take turns, and
        # the losers see CLAIMED. UNIQUE(serial_code) is the backstop behind it.
        unit = serial_repo.get_serial(db, code, for_update=True)
        if unit is None:
            log("UNKNOWN", "Claim for a code that is not registered")
            _commit_then_raise(db, NotFound(f"Serial {code} tidak terdaftar"))

        existing = repo.get_claim_by_serial(db, code)
        if existing is not None:
            if existing.account_id == claim.account_id:
                db.rollback()
                return existing, False  # idempotent retry by the owner
            reason = "Serial already claimed by another account"
            log("SUSPICIOUS", reason)
            _commit_then_raise(db, Conflict(reason))

        if unit.level != "UNIT":
            reason = f"{unit.level} cannot be claimed, only single units carry points"
            log("REJECTED", reason)
            _commit_then_raise(db, NotClaimable(reason))

        if unit.status != "SOLD":
            reason = f"Claim attempted while status is {unit.status}, not sold through a cashier"
            log("SUSPICIOUS", reason)
            _commit_then_raise(db, NotClaimable(reason))

        since = now - timedelta(hours=cfg.RATE_WINDOW_HOURS)
        if repo.count_claims_since(db, claim.account_id, since) >= cfg.MAX_CLAIMS_PER_ACCOUNT_PER_DAY:
            reason = f"Account exceeded {cfg.MAX_CLAIMS_PER_ACCOUNT_PER_DAY} claims in {cfg.RATE_WINDOW_HOURS}h"
            log("SUSPICIOUS", reason)
            _commit_then_raise(db, RateLimited(reason))

        # Anomalies hold the points for review instead of paying out.
        reasons = anomaly.detect(db, unit, claim.lat, claim.lng, claim.region_code, True, now)
        if reasons:
            reason = "; ".join(reasons)
            log("SUSPICIOUS", reason)
            repo.add_held_claim(db, code, claim.account_id, reason)
            _commit_then_raise(db, ClaimHeld(reason))

        claim_id = repo.insert_claim(db, code, claim.account_id, cfg.POINTS_PER_UNIT)
        if claim_id is None:
            raise Conflict("Serial already claimed")  # backstop; rolled back below
        unit.status = "CLAIMED"
        unit.updated_at = now
        log("ACCEPTED", f"Claimed by {claim.account_id}")
        db.commit()
    except Exception:
        db.rollback()  # no-op for errors raised after _commit_then_raise
        raise
    return repo.get_claim_by_serial(db, code), True


def resolve_held_claim(
    db: Session, held_id: int, approve: bool, note: str | None
) -> HeldClaim:
    """Approve (pay the points) or reject a held claim. Repeating the same decision is harmless.

    Lock order matches claim_points: serial row first, then the held row.
    """
    try:
        held = repo.get_held_claim(db, held_id)
        if held is None:
            raise NotFound(f"Klaim tertahan {held_id} tidak ditemukan")
        unit = serial_repo.get_serial(db, held.serial_code, for_update=True)
        held = repo.get_held_claim(db, held_id, for_update=True)
        target = "APPROVED" if approve else "REJECTED"
        if held.status != "PENDING":
            if held.status == target:
                db.rollback()
                return held  # same decision twice: nothing to do
            raise Conflict(f"Klaim ini sudah diputuskan: {held.status}")

        now = datetime.now(timezone.utc)
        if approve:
            if unit is None or unit.status != "SOLD":
                raise Conflict("Unit tidak lagi berstatus SOLD, klaim tidak bisa disetujui")
            if repo.insert_claim(db, held.serial_code, held.account_id, cfg.POINTS_PER_UNIT) is None:
                raise Conflict("Serial ini sudah diklaim akun lain")
            unit.status = "CLAIMED"
            unit.updated_at = now
            serial_repo.add_scan_event(
                db, serial_code=held.serial_code, lat=None, lng=None, region_code=None,
                scanned_at=now, source="CONSUMER", actor=held.account_id,
                result="ACCEPTED", reason="Claim approved after review",
            )
        held.status = target
        held.resolved_at = now
        held.resolution_note = note
        db.commit()
    except Exception:
        db.rollback()
        raise
    return held


def list_held_claims_page(db: Session, page: PageParams, status) -> dict:
    rows, total = repo.search_held_claims(db, page, status)
    return page_dict(rows, total, page)


def _commit_then_raise(db: Session, error: Exception) -> None:
    db.commit()  # keep the audit event of a rejected attempt
    raise error


def account_points(db: Session, account_id: str) -> dict:
    points, claims = repo.account_summary(db, account_id)
    return {"account_id": account_id, "points": points, "claims": claims}


def list_claims_page(db: Session, page: PageParams, account_id, serial_code) -> dict:
    claims, total = repo.search_claims(db, page, account_id, serial_code)
    return page_dict(claims, total, page)
