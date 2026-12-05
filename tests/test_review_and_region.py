"""Server-side region, leakage sample threshold, and review of held loyalty claims."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db import SessionLocal
from app.models import Distributor, HeldClaim, LoyaltyClaim, SerialUnit
from app.serial import regions
from app.serial.signing import sign

PALLET = "B1-P001"
UNIT = "B1-P001-C001-U0001"
UNIT2 = "B1-P001-C001-U0002"
JAKARTA = {"lat": -6.2088, "lng": 106.8456}
SURABAYA = {"lat": -7.2575, "lng": 112.7521}
BANDUNG = {"lat": -6.9175, "lng": 107.6191}


@pytest.fixture
def stocked(client: TestClient) -> int:
    with SessionLocal() as db:
        dist = Distributor(name="Dist JKT", region_code="JKT")
        db.add(dist)
        db.commit()
        dist_id = dist.id
    client.post("/batches", json={"id": "B1", "sku": "NUTRI-001", "mfg_location": "Cikarang"})
    client.post("/batches/B1/generate", json={"pallets": 1, "cartons_per_pallet": 1, "units_per_carton": 3})
    for target, source in (("IN_WAREHOUSE", "WAREHOUSE"), ("DISTRIBUTED", "DISTRIBUTOR")):
        client.post("/scan", json={"qr": sign(PALLET), "source": source, "target_status": target, "distributor_id": dist_id})
    return dist_id


def sell(client: TestClient, code: str) -> None:
    assert client.post("/scan", json={"qr": sign(code), "source": "CASHIER", "target_status": "SOLD"}).status_code == 200


def claim(client: TestClient, code: str, account: str = "acc-1", **extra):
    return client.post("/loyalty/claim", json={"qr": sign(code), "account_id": account, **extra})


def hold_claim(client: TestClient, code: str, account: str = "acc-1") -> None:
    """Make a claim held: scanned in Jakarta, then claimed from Surabaya."""
    sell(client, code)
    client.get(f"/verify/{sign(code)}", params=JAKARTA)
    assert claim(client, code, account, **SURABAYA).status_code == 409


def held(client: TestClient, status: str | None = None) -> list[dict]:
    params = {"status": status} if status else {}
    return client.get("/loyalty/held-claims", params=params).json()["items"]


# --- Region from coordinates ---

def test_region_from_coordinates() -> None:
    assert regions.region_from_coordinates(**{"lat": JAKARTA["lat"], "lng": JAKARTA["lng"]}) == "JKT"
    assert regions.region_from_coordinates(SURABAYA["lat"], SURABAYA["lng"]) == "SBY"
    assert regions.region_from_coordinates(BANDUNG["lat"], BANDUNG["lng"]) is None


def test_forged_region_is_ignored_when_coordinates_exist(client, stocked) -> None:
    """Scanned in Surabaya but the client claims JKT: the server still flags gray-market."""
    resp = client.get(f"/verify/{sign(UNIT)}", params={**SURABAYA, "region_code": "JKT"}).json()
    assert resp["verdict"] == "MENCURIGAKAN"
    assert "Gray-market" in resp["reason"]


def test_client_region_is_kept_without_coordinates(client, stocked) -> None:
    resp = client.get(f"/verify/{sign(UNIT)}", params={"region_code": "SBY"}).json()
    assert "Gray-market" in resp["reason"]


# --- Leakage sample threshold ---

def test_leakage_report_flags_small_sample(client, stocked) -> None:
    client.get(f"/verify/{sign(UNIT)}", params=SURABAYA)
    report = client.get(f"/distributors/{stocked}/leakage-report").json()
    assert report["leakage_pct"] == 100.0
    assert report["low_sample"] is True
    assert report["min_sample"] >= 2


# --- Held claim review ---

def test_held_claim_is_queued_once_per_account(client, stocked) -> None:
    hold_claim(client, UNIT)
    claim(client, UNIT, "acc-1", **SURABAYA)  # retry
    rows = held(client, "PENDING")
    assert len(rows) == 1
    assert (rows[0]["serial_code"], rows[0]["account_id"]) == (UNIT, "acc-1")
    assert "Impossible travel" in rows[0]["reason"]


def test_approve_pays_points_and_claims_unit(client, stocked) -> None:
    hold_claim(client, UNIT)
    held_id = held(client)[0]["id"]
    resp = client.post(f"/loyalty/held-claims/{held_id}/approve", json={"note": "pelanggan valid"})
    assert resp.status_code == 200
    assert resp.json()["status"] == "APPROVED"
    assert client.get("/loyalty/accounts/acc-1/points").json()["points"] == 10
    with SessionLocal() as db:
        assert db.get(SerialUnit, UNIT).status == "CLAIMED"


def test_reject_pays_nothing(client, stocked) -> None:
    hold_claim(client, UNIT)
    held_id = held(client)[0]["id"]
    assert client.post(f"/loyalty/held-claims/{held_id}/reject", json={"note": "QR difoto"}).status_code == 200
    assert client.get("/loyalty/accounts/acc-1/points").json()["points"] == 0
    with SessionLocal() as db:
        assert db.get(SerialUnit, UNIT).status == "SOLD"
    assert held(client, "REJECTED")[0]["resolution_note"] == "QR difoto"


def test_same_decision_twice_is_harmless_opposite_is_conflict(client, stocked) -> None:
    hold_claim(client, UNIT)
    held_id = held(client)[0]["id"]
    assert client.post(f"/loyalty/held-claims/{held_id}/approve", json={}).status_code == 200
    assert client.post(f"/loyalty/held-claims/{held_id}/approve", json={}).status_code == 200
    assert client.post(f"/loyalty/held-claims/{held_id}/reject", json={}).status_code == 409
    assert client.get("/loyalty/accounts/acc-1/points").json()["points"] == 10  # paid once


def test_approve_fails_when_serial_already_claimed_by_someone_else(client, stocked) -> None:
    hold_claim(client, UNIT, "acc-held")
    with SessionLocal() as db:
        db.add(LoyaltyClaim(serial_code=UNIT, account_id="other", points=10))
        db.commit()
    held_id = held(client)[0]["id"]
    assert client.post(f"/loyalty/held-claims/{held_id}/approve", json={}).status_code == 409
    assert client.get("/loyalty/accounts/acc-held/points").json()["points"] == 0


def test_unknown_held_claim_is_404(client) -> None:
    assert client.post("/loyalty/held-claims/9999/approve", json={}).status_code == 404


def test_parallel_approvals_pay_exactly_once(client, stocked) -> None:
    hold_claim(client, UNIT)
    held_id = held(client)[0]["id"]

    def go(_: int) -> int:
        return client.post(f"/loyalty/held-claims/{held_id}/approve", json={}).status_code

    with ThreadPoolExecutor(8) as pool:
        codes = list(pool.map(go, range(8)))
    assert set(codes) == {200}
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(LoyaltyClaim)) == 1
        assert db.scalar(select(func.count()).select_from(HeldClaim)) == 1
