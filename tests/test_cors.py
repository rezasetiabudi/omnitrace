import os
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent


def preflight(client: TestClient, origin: str):
    return client.options(
        "/orders",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type,idempotency-key",
        },
    )


def test_vite_dev_origin_is_allowed(client: TestClient) -> None:
    resp = preflight(client, "http://localhost:5173")
    assert resp.status_code == 200
    assert resp.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "idempotency-key" in resp.headers["access-control-allow-headers"].lower()


def test_simple_get_from_allowed_origin_carries_the_header(client: TestClient) -> None:
    resp = client.get("/locations", headers={"Origin": "http://localhost:5173"})
    assert resp.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_other_origins_get_no_cors_header(client: TestClient) -> None:
    assert preflight(client, "https://evil.example").headers.get("access-control-allow-origin") is None
    resp = client.get("/locations", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in resp.headers


def test_wildcard_origin_is_refused_at_startup() -> None:
    result = subprocess.run(
        [sys.executable, "-c", "import app.config"],
        cwd=ROOT, env={**os.environ, "CORS_ORIGINS": "http://localhost:5173,*"},
        capture_output=True, text=True,
    )
    assert result.returncode != 0
    assert "explicit origins" in result.stderr
