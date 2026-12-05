import os

# Must be set before the app modules are imported, because the engine is created at import time.
# Tests use real Postgres (not SQLite) so row locking & constraints
# behave the same as in production.
os.environ["DATABASE_URL"] = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://omnitrace:omnitrace@localhost:5432/app_test",
)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db import Base, engine  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(autouse=True)
def clean_db() -> None:
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)


@pytest.fixture
def client() -> TestClient:
    with TestClient(app) as c:
        yield c
