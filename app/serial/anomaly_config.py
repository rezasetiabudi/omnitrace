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
