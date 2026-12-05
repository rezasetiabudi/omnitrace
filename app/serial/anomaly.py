"""Scan anomaly detection. Pure functions + queries through the repository.

Detection result = a list of reasons (strings). Empty = no anomaly.
"""

from datetime import datetime, timedelta
from math import asin, cos, radians, sin, sqrt

from sqlalchemy.orm import Session

from app.errors import NotFound
from app.models import SerialUnit
from app.serial import anomaly_config as cfg
from app.serial import repository as repo

EARTH_RADIUS_KM = 6371.0


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    d_lat, d_lng = radians(lat2 - lat1), radians(lng2 - lng1)
    a = sin(d_lat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(d_lng / 2) ** 2
    return 2 * EARTH_RADIUS_KM * asin(sqrt(a))


def impossible_travel(
    prev_lat: float, prev_lng: float, prev_at: datetime,
    lat: float, lng: float, now: datetime,
) -> str | None:
    km = haversine_km(prev_lat, prev_lng, lat, lng)
    if km < cfg.MIN_DISTANCE_KM:
        return None
    # At least 1 second so two "simultaneous" scans never divide by zero.
    hours = max((now - prev_at).total_seconds(), 1.0) / 3600
    speed = km / hours
    if speed <= cfg.MAX_TRAVEL_SPEED_KMH:
        return None
    return f"Impossible travel: {km:.0f} km dalam {hours * 60:.0f} menit ({speed:.0f} km/jam)"


def detect(
    db: Session,
    unit: SerialUnit,
    lat: float | None,
    lng: float | None,
    region_code: str | None,
    is_consumer: bool,
    now: datetime,
) -> list[str]:
    reasons: list[str] = []

    if lat is not None and lng is not None:
        prev = repo.last_located_scan(db, unit.code, now)
        if prev is not None:
            reason = impossible_travel(prev.lat, prev.lng, prev.scanned_at, lat, lng, now)
            if reason:
                reasons.append(reason)

    if unit.allocated_distributor_id is not None and region_code is not None:
        distributor = repo.get_distributor(db, unit.allocated_distributor_id)
        if distributor and distributor.region_code != region_code:
            reasons.append(
                f"Gray-market: dialokasikan ke {distributor.name} "
                f"({distributor.region_code}) tapi discan di {region_code}"
            )

    if is_consumer and unit.status in ("SOLD", "CLAIMED"):
        since = now - timedelta(hours=cfg.REPEAT_SCAN_WINDOW_HOURS)
        if repo.count_consumer_scans(db, unit.code, since) >= cfg.REPEAT_SCAN_MAX:
            reasons.append(
                f"Scan berulang: lebih dari {cfg.REPEAT_SCAN_MAX}x "
                f"dalam {cfg.REPEAT_SCAN_WINDOW_HOURS} jam"
            )
    return reasons


def list_anomalies(db: Session) -> list[dict]:
    return [
        {
            "serial_code": e.serial_code,
            "scanned_at": e.scanned_at.isoformat(),
            "region_code": e.region_code,
            "source": e.source,
            "reason": e.reason,
        }
        for e in repo.list_suspicious_events(db, cfg.ANOMALY_LIST_LIMIT)
    ]


def leakage_report(db: Session, distributor_id: int) -> dict:
    distributor = repo.get_distributor(db, distributor_id)
    if distributor is None:
        raise NotFound(f"Distributor {distributor_id} tidak ditemukan")
    counts = repo.leakage_counts(db, distributor_id, distributor.region_code)
    scanned = counts["scanned_units"]
    return {
        "distributor": distributor.name,
        "region_code": distributor.region_code,
        **counts,
        "min_sample": cfg.LEAKAGE_MIN_SAMPLE,
        # Below the minimum the percentage is shown but must not be acted on.
        "low_sample": scanned < cfg.LEAKAGE_MIN_SAMPLE,
        # Denominator = units already scanned, not the whole allocation: units
        # never scanned have no location evidence yet.
        "leakage_pct": round(100 * counts["leaked_units"] / scanned, 1) if scanned else 0.0,
    }
