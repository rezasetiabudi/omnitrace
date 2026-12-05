"""Server-side region lookup from GPS coordinates.

Why: a client-supplied region_code can be forged, so a faker could always send
the "right" region and hide a gray-market scan. Coordinates are harder to fake
consistently (the impossible-travel rule also uses them), so when they are
present the server decides the region and ignores the client's value.
"""

from app.serial.anomaly_config import REGION_CENTERS


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    # Local import: anomaly imports this module's config, keep the cycle out.
    from app.serial.anomaly import haversine_km

    return haversine_km(lat1, lng1, lat2, lng2)


def region_from_coordinates(lat: float, lng: float) -> str | None:
    """Nearest known region whose radius contains the point, else None."""
    best: tuple[float, str] | None = None
    for code, (c_lat, c_lng, radius_km) in REGION_CENTERS.items():
        km = _haversine_km(lat, lng, c_lat, c_lng)
        if km <= radius_km and (best is None or km < best[0]):
            best = (km, code)
    return best[1] if best else None


def effective_region(
    lat: float | None, lng: float | None, client_region: str | None
) -> str | None:
    """Coordinates win. Without them the client value is kept (unverified).

    A point outside every known region gives None (no gray-market check)
    instead of trusting the client, otherwise the forgery would still work.
    """
    if lat is not None and lng is not None:
        return region_from_coordinates(lat, lng)
    return client_region
