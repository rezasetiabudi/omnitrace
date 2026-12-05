"""All anomaly detection thresholds live here. Rationale for the numbers: DECISIONS.md D-10."""

# Maximum plausible speed between two scans of the same serial. A looser value
# would let commercial flights (~800 km/h) pass; 120 km/h ~ highway driving.
MAX_TRAVEL_SPEED_KMH = 120.0

# Distances below this are treated as GPS noise / the same person moving within one area.
MIN_DISTANCE_KM = 5.0

# A consumer may reasonably scan a product several times (check, claim, show a friend).
REPEAT_SCAN_WINDOW_HOURS = 24
REPEAT_SCAN_MAX = 5

# Maximum number of anomalies returned by GET /anomalies.
ANOMALY_LIST_LIMIT = 100

# Region centers used to derive region_code from coordinates on the server:
# code -> (lat, lng, radius_km). Points outside every radius have no region.
REGION_CENTERS = {
    "JKT": (-6.2088, 106.8456, 60.0),
    "SBY": (-7.2575, 112.7521, 60.0),
}

# Leakage percentage is noisy on tiny samples (1 of 1 unit = 100%). Below this
# many scanned units the report says so instead of presenting a firm number.
LEAKAGE_MIN_SAMPLE = 10
