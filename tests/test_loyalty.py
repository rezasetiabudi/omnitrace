"""Case 2: points only for sold units, one claim per serial, fraud resistant."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db import SessionLocal
from app.loyalty import config as loyalty_config
from app.models import Distributor, LoyaltyClaim, ScanEvent, SerialUnit
from app.serial.signing import sign

PALLET = "B1-P001"
CARTON = "B1-P001-C001"
UNIT = "B1-P001-C001-U0001"
UNIT2 = "B1-P001-C001-U0002"

JAKARTA = {"lat": -6.2088, "lng": 106.8456}
SURABAYA = {"lat": -7.2575, "lng": 112.7521}


@pytest.fixture
def stocked(client: TestClient) -> int:
    """A batch whose units are DISTRIBUTED (on the shelf, not sold). Returns distributor id."""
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
    resp = client.post("/scan", json={"qr": sign(code), "source": "CASHIER", "target_status": "SOLD"})
    assert resp.status_code == 200


def claim(client: TestClient, code: str, account: str = "acc-1", **extra):
    return client.post("/loyalty/claim", json={"qr": sign(code), "account_id": account, **extra})


def status_of(code: str) -> str:
    with SessionLocal() as db:
        return db.get(SerialUnit, code).status


def balance(client: TestClient, account: str) -> dict:
    return client.get(f"/loyalty/accounts/{account}/points").json()


def test_claim_sold_unit_awards_points(client, stocked) -> None:
    sell(client, UNIT)
    resp = claim(client, UNIT)
    assert resp.status_code == 201
    assert resp.json()["points"] == loyalty_config.POINTS_PER_UNIT
    assert status_of(UNIT) == "CLAIMED"
    assert balance(client, "acc-1") == {"account_id": "acc-1", "points": 10, "claims": 1}


def test_shelf_scan_cannot_claim(client, stocked) -> None:
    """The case-2 fraud: a cashier scans QR codes on the shelf before any sale."""
    resp = claim(client, UNIT, account="cashier-evil")
    assert resp.status_code == 409
    assert resp.json()["error"] == "NOT_CLAIMABLE"
    assert balance(client, "cashier-evil")["points"] == 0
    assert status_of(UNIT) == "DISTRIBUTED"
    with SessionLocal() as db:
        event = db.scalars(select(ScanEvent).where(ScanEvent.serial_code == UNIT).order_by(ScanEvent.id.desc())).first()
    assert (event.result, event.actor) == ("SUSPICIOUS", "cashier-evil")  # kept as evidence


def test_claim_is_one_per_serial_across_accounts(client, stocked) -> None:
    sell(client, UNIT)
    assert claim(client, UNIT, account="owner").status_code == 201
    resp = claim(client, UNIT, account="thief")
    assert resp.status_code == 409
    assert resp.json()["error"] == "CONFLICT"
    assert balance(client, "thief")["points"] == 0
    assert balance(client, "owner")["points"] == 10


def test_same_account_retry_is_idempotent(client, stocked) -> None:
    sell(client, UNIT)
    first, again = claim(client, UNIT), claim(client, UNIT)
    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json()["already_claimed_by_you"] is True
    assert balance(client, "acc-1")["points"] == 10  # not paid twice
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(LoyaltyClaim)) == 1


def test_parallel_claims_from_many_accounts_pay_exactly_once(client, stocked) -> None:
    sell(client, UNIT)

    def go(n: int) -> int:
        return claim(client, UNIT, account=f"acc-{n}").status_code

    with ThreadPoolExecutor(max_workers=20) as pool:
        codes = list(pool.map(go, range(20)))

    assert codes.count(201) == 1
    assert codes.count(409) == 19
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(LoyaltyClaim)) == 1
        assert db.scalar(select(func.sum(LoyaltyClaim.points))) == 10


def test_pallet_and_carton_cannot_be_claimed(client, stocked) -> None:
    for code in (PALLET, CARTON):
        resp = claim(client, code)
        assert resp.status_code == 409
        assert resp.json()["error"] == "NOT_CLAIMABLE"


def test_forged_qr_rejected_without_touching_db(client, stocked) -> None:
    resp = client.post("/loyalty/claim", json={"qr": f"{UNIT}.0000000000000000", "account_id": "x"})
    assert resp.status_code == 400
    with SessionLocal() as db:
        assert db.scalars(select(ScanEvent).where(ScanEvent.actor == "x")).all() == []


def test_unregistered_but_signed_code_is_404(client, stocked) -> None:
    assert claim(client, "FAKE-1").status_code == 404


def test_rate_limit_per_account(client, stocked, monkeypatch) -> None:
    monkeypatch.setattr(loyalty_config, "MAX_CLAIMS_PER_ACCOUNT_PER_DAY", 2)
    for code in (UNIT, UNIT2, "B1-P001-C001-U0003"):
        sell(client, code)
    assert claim(client, UNIT).status_code == 201
    assert claim(client, UNIT2).status_code == 201
    resp = claim(client, "B1-P001-C001-U0003")
    assert resp.status_code == 429
    assert resp.json()["error"] == "RATE_LIMITED"
    assert balance(client, "acc-1")["points"] == 20
    assert claim(client, "B1-P001-C001-U0003", account="acc-2").status_code == 201  # per account only


def test_claim_held_when_scan_pattern_is_impossible(client, stocked) -> None:
    sell(client, UNIT)
    client.get(f"/verify/{sign(UNIT)}", params=JAKARTA)  # photo of the QR scanned in Jakarta
    resp = claim(client, UNIT, **SURABAYA)  # seconds later, "claimed" from Surabaya
    assert resp.status_code == 409
    assert resp.json()["error"] == "CLAIM_HELD_FOR_REVIEW"
    assert "Impossible travel" in resp.json()["detail"]
    assert balance(client, "acc-1")["points"] == 0
    assert status_of(UNIT) == "SOLD"  # still SOLD, not CLAIMED


def test_claimed_unit_still_verifies_as_genuine(client, stocked) -> None:
    sell(client, UNIT)
    claim(client, UNIT)
    result = client.get(f"/verify/{sign(UNIT)}").json()
    assert result["verdict"] == "ASLI"
    assert "CLAIMED" in result["reason"]


def test_claim_requires_account_id(client, stocked) -> None:
    resp = client.post("/loyalty/claim", json={"qr": sign(UNIT), "account_id": ""})
    assert resp.status_code == 422
