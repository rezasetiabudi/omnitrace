from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db import SessionLocal
from app.models import Distributor, ScanEvent, SerialUnit
from app.serial import anomaly
from app.serial.signing import sign

PALLET = "B1-P001"
CARTON = "B1-P001-C001"
UNIT = "B1-P001-C001-U0001"

JAKARTA = (-6.2088, 106.8456)
SURABAYA = (-7.2575, 112.7521)


@pytest.fixture
def batch(client: TestClient) -> None:
    client.post("/batches", json={"id": "B1", "sku": "NUTRI-001", "mfg_location": "Cikarang"})
    resp = client.post(
        "/batches/B1/generate",
        json={"pallets": 1, "cartons_per_pallet": 2, "units_per_carton": 3},
    )
    assert resp.json() == {"pallets": 1, "cartons": 2, "units": 6}


@pytest.fixture
def distributor_jkt() -> int:
    with SessionLocal() as db:
        d = Distributor(name="Dist Jakarta", region_code="JKT")
        db.add(d)
        db.commit()
        return d.id


def scan(client: TestClient, code: str, target: str, source: str = "WAREHOUSE", **extra):
    body = {"qr": sign(code), "source": source, "target_status": target, **extra}
    return client.post("/scan", json=body)


def status_of(code: str) -> str:
    with SessionLocal() as db:
        return db.get(SerialUnit, code).status


def events(code: str) -> list[ScanEvent]:
    with SessionLocal() as db:
        return list(db.scalars(select(ScanEvent).where(ScanEvent.serial_code == code)))


def test_valid_transitions_full_lifecycle(client, batch, distributor_jkt) -> None:
    assert scan(client, UNIT, "IN_WAREHOUSE").status_code == 200
    assert scan(client, UNIT, "DISTRIBUTED", distributor_id=distributor_jkt).status_code == 200
    assert scan(client, UNIT, "SOLD", source="CASHIER").status_code == 200
    assert scan(client, UNIT, "CLAIMED", source="CONSUMER").status_code == 200
    assert status_of(UNIT) == "CLAIMED"
    assert [e.result for e in events(UNIT)] == ["ACCEPTED"] * 4


def test_illegal_transition_rejected_and_logged(client, batch) -> None:
    resp = scan(client, UNIT, "SOLD", source="CASHIER")  # skips ahead from PRODUCED
    assert resp.status_code == 409
    assert resp.json()["error"] == "INVALID_TRANSITION"
    assert status_of(UNIT) == "PRODUCED"
    assert [e.result for e in events(UNIT)] == ["REJECTED"]


def test_cannot_go_backwards(client, batch) -> None:
    scan(client, UNIT, "IN_WAREHOUSE")
    assert scan(client, UNIT, "IN_WAREHOUSE").status_code == 409


def test_forged_signature_rejected_before_touching_db(client, batch) -> None:
    forged = f"{UNIT}.0000000000000000"
    resp = client.post("/scan", json={"qr": forged, "source": "WAREHOUSE", "target_status": "IN_WAREHOUSE"})
    assert resp.status_code == 400
    assert resp.json()["error"] == "BAD_SIGNATURE"
    assert status_of(UNIT) == "PRODUCED"
    assert events(UNIT) == []

    verdict = client.get(f"/verify/{forged}").json()
    assert verdict["verdict"] == "TIDAK DIKENAL"
    assert events(UNIT) == []


def test_pallet_transition_cascades_to_all_children(client, batch) -> None:
    assert scan(client, PALLET, "IN_WAREHOUSE").status_code == 200
    with SessionLocal() as db:
        statuses = set(db.scalars(select(SerialUnit.status)))
    assert statuses == {"IN_WAREHOUSE"}  # 1 pallet + 2 cartons + 6 units


def test_cascade_leaves_already_advanced_children_alone(client, batch, distributor_jkt) -> None:
    scan(client, PALLET, "IN_WAREHOUSE")
    # One carton ships ahead (e.g. opened and sold retail).
    scan(client, CARTON, "DISTRIBUTED", distributor_id=distributor_jkt)
    scan(client, PALLET, "DISTRIBUTED", distributor_id=distributor_jkt)

    with SessionLocal() as db:
        counts = dict(db.execute(select(SerialUnit.status, func.count()).group_by(SerialUnit.status)).all())
    assert counts == {"DISTRIBUTED": 9}
    assert status_of(UNIT) == "DISTRIBUTED"


def test_distributed_requires_valid_distributor(client, batch) -> None:
    scan(client, UNIT, "IN_WAREHOUSE")
    assert scan(client, UNIT, "DISTRIBUTED").status_code == 400
    assert scan(client, UNIT, "DISTRIBUTED", distributor_id=999).status_code == 400
    assert status_of(UNIT) == "IN_WAREHOUSE"


def test_verify_unsold_stock_is_suspicious(client, batch) -> None:
    result = client.get(f"/verify/{sign(UNIT)}").json()  # still PRODUCED
    assert result["verdict"] == "MENCURIGAKAN"


def test_verify_unregistered_but_signed_code_is_unknown_and_logged(client, batch) -> None:
    result = client.get(f"/verify/{sign('FAKE-123')}").json()
    assert result["verdict"] == "TIDAK DIKENAL"
    assert [e.result for e in events("FAKE-123")] == ["UNKNOWN"]


def test_verify_genuine_product_in_market(client, batch, distributor_jkt) -> None:
    scan(client, UNIT, "IN_WAREHOUSE")
    scan(client, UNIT, "DISTRIBUTED", distributor_id=distributor_jkt)
    assert client.get(f"/verify/{sign(UNIT)}", params={"region_code": "JKT"}).json()["verdict"] == "ASLI"


def test_impossible_travel_function() -> None:
    t0 = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)
    far_soon = anomaly.impossible_travel(*JAKARTA, t0, *SURABAYA, t0 + timedelta(minutes=5))
    far_later = anomaly.impossible_travel(*JAKARTA, t0, *SURABAYA, t0 + timedelta(hours=24))
    near_soon = anomaly.impossible_travel(*JAKARTA, t0, -6.21, 106.85, t0 + timedelta(minutes=5))
    assert "Impossible travel" in far_soon
    assert far_later is None  # ~27 km/h, plausible
    assert near_soon is None  # below MIN_DISTANCE_KM


def test_impossible_travel_detected_on_consumer_scan(client, batch, distributor_jkt) -> None:
    scan(client, UNIT, "IN_WAREHOUSE")
    scan(client, UNIT, "DISTRIBUTED", distributor_id=distributor_jkt)

    first = client.get(f"/verify/{sign(UNIT)}", params={"lat": JAKARTA[0], "lng": JAKARTA[1]}).json()
    second = client.get(f"/verify/{sign(UNIT)}", params={"lat": SURABAYA[0], "lng": SURABAYA[1]}).json()
    assert first["verdict"] == "ASLI"
    assert second["verdict"] == "MENCURIGAKAN"
    assert "Impossible travel" in second["reason"]
    assert any(a["serial_code"] == UNIT for a in client.get("/anomalies").json())


def test_gray_market_detected_and_leakage_report(client, batch, distributor_jkt) -> None:
    scan(client, PALLET, "IN_WAREHOUSE")
    scan(client, PALLET, "DISTRIBUTED", distributor_id=distributor_jkt)
    units = [f"B1-P001-C001-U000{n}" for n in (1, 2, 3)] + ["B1-P001-C002-U0001"]

    verdicts = []
    for code, region in zip(units, ["JKT", "JKT", "JKT", "SBY"]):
        verdicts.append(client.get(f"/verify/{sign(code)}", params={"region_code": region}).json())

    assert [v["verdict"] for v in verdicts] == ["ASLI", "ASLI", "ASLI", "MENCURIGAKAN"]
    assert "Gray-market" in verdicts[3]["reason"]

    report = client.get(f"/distributors/{distributor_jkt}/leakage-report").json()
    assert report["allocated_units"] == 6
    assert report["scanned_units"] == 4
    assert report["leaked_units"] == 1
    assert report["leakage_pct"] == 25.0


def test_gray_market_does_not_block_physical_sale(client, batch, distributor_jkt) -> None:
    scan(client, UNIT, "IN_WAREHOUSE")
    scan(client, UNIT, "DISTRIBUTED", distributor_id=distributor_jkt)
    resp = scan(client, UNIT, "SOLD", source="CASHIER", region_code="SBY")
    assert resp.status_code == 200  # the physical sale is still recorded
    assert events(UNIT)[-1].result == "SUSPICIOUS"


def test_repeat_scans_flagged(client, batch, distributor_jkt) -> None:
    scan(client, UNIT, "IN_WAREHOUSE")
    scan(client, UNIT, "DISTRIBUTED", distributor_id=distributor_jkt)
    scan(client, UNIT, "SOLD", source="CASHIER")
    verdicts = [client.get(f"/verify/{sign(UNIT)}").json()["verdict"] for _ in range(7)]
    assert verdicts[:5] == ["ASLI"] * 5
    assert verdicts[5] == "MENCURIGAKAN"


# --- batch generation & concurrency -------------------------------------

def test_generate_twice_is_rejected_without_duplicating(client, batch) -> None:
    resp = client.post(
        "/batches/B1/generate",
        json={"pallets": 1, "cartons_per_pallet": 2, "units_per_carton": 3},
    )
    assert resp.status_code == 409
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(SerialUnit)) == 9  # 1 + 2 + 6


def test_generate_for_unknown_batch_is_404(client) -> None:
    resp = client.post(
        "/batches/NOPE/generate",
        json={"pallets": 1, "cartons_per_pallet": 1, "units_per_carton": 1},
    )
    assert resp.status_code == 404


def test_duplicate_batch_is_rejected(client, batch) -> None:
    resp = client.post("/batches", json={"id": "B1", "sku": "X", "mfg_location": "Y"})
    assert resp.status_code == 409


def test_hierarchy_links_parent_to_child(client, batch) -> None:
    with SessionLocal() as db:
        unit = db.get(SerialUnit, UNIT)
        carton = db.get(SerialUnit, CARTON)
        assert (unit.level, unit.parent_code) == ("UNIT", CARTON)
        assert (carton.level, carton.parent_code) == ("CARTON", PALLET)
        assert db.get(SerialUnit, PALLET).parent_code is None


def test_qr_endpoint_returns_verifiable_payload(client, batch) -> None:
    qr = client.get(f"/serials/{UNIT}/qr").json()["qr"]
    assert qr == sign(UNIT)
    assert client.get("/serials/NOPE/qr").status_code == 404


def test_concurrent_scans_of_same_serial_only_one_wins(client, batch, distributor_jkt) -> None:
    from concurrent.futures import ThreadPoolExecutor

    scan(client, UNIT, "IN_WAREHOUSE")

    def go(_: int) -> int:
        return scan(client, UNIT, "DISTRIBUTED", distributor_id=distributor_jkt).status_code

    with ThreadPoolExecutor(max_workers=10) as pool:
        codes = list(pool.map(go, range(10)))

    assert codes.count(200) == 1
    assert codes.count(409) == 9
    results = [e.result for e in events(UNIT)]
    assert results.count("ACCEPTED") == 2  # IN_WAREHOUSE + the one winning DISTRIBUTED
    assert results.count("REJECTED") == 9  # every loser is audited
    assert status_of(UNIT) == "DISTRIBUTED"


def test_qr_with_tampered_code_is_rejected(client, batch) -> None:
    other_unit = "B1-P001-C001-U0002"
    stolen_signature = sign(UNIT).split(".")[1]
    resp = client.post(
        "/scan",
        json={"qr": f"{other_unit}.{stolen_signature}", "source": "WAREHOUSE", "target_status": "IN_WAREHOUSE"},
    )
    assert resp.status_code == 400  # a signature is only valid for its own code
    assert status_of(other_unit) == "PRODUCED"
