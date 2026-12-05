import os

DATABASE_URL: str = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg://omnitrace:omnitrace@localhost:5432/app",
)
HMAC_SECRET: str = os.getenv("HMAC_SECRET", "dev-secret-change-me")
