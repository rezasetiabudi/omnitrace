import os

DATABASE_URL: str = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg://omnitrace:omnitrace@localhost:5432/app",
)
HMAC_SECRET: str = os.getenv("HMAC_SECRET", "dev-secret-change-me")

# Explicit origins only: the UI dev server by default (Vite).
CORS_ORIGINS: list[str] = [
    o.strip()
    for o in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",")
    if o.strip()
]
if "*" in CORS_ORIGINS:
    raise ValueError("CORS_ORIGINS must list explicit origins, not '*'")
