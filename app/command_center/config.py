"""Command center thresholds. Rationale for the numbers: DECISIONS.md D-17."""

# Window used to compute the average daily sales.
SALES_WINDOW_DAYS = 7

# Days of Inventory below this value raises a runout alert.
DOI_ALERT_DAYS = 7.0

# Number of most recent anomalies shown on the dashboard.
RECENT_ANOMALY_LIMIT = 10
