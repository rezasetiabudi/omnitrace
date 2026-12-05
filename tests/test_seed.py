"""The seed data is what the UI and the manual show, so it must keep producing
the cases it claims to. These tests run the real seed and check, through the
API, that every scenario is detected by the system.
"""

import pytest
from fastapi.testclient import TestClient

from app.db import SessionLocal
from scripts.seed import seed
from scripts.seed_scenarios import seed_scenarios

BATCH = "B2026002"


def unit(carton: int, number: int) -> str:
    return f"{BATCH}-P001-C{carton:03d}-U{number:04d}"


@pytest.fixture
def seeded() -> dict:
    with SessionLocal() as db:
        ids = seed(db)
        seed_scenarios(db, ids)
    return ids


def reasons_by_serial(client: TestClient) -> dict[str, list[str]]:
    result: dict[str, list[str]] = {}
    for item in client.get("/anomalies").json():
        result.setdefault(item["serial_code"], []).append(item["reason"])
    return result


def test_base_seed_alone_adds_no_scenario_data(client: TestClient) -> None:
    # scripts/demo.py relies on seed() being exactly the base data.
    with SessionLocal() as db:
        seed(db)
    assert client.get("/orders").json()["total"] == 0
    assert client.get("/scan-events").json()["total"] == 0
    assert client.get("/loyalty/claims").json()["total"] == 0


def test_impossible_travel_cases(client: TestClient, seeded: dict) -> None:
    reasons = reasons_by_serial(client)
    far = " ".join(reasons[unit(1, 4)])
    assert "Impossible travel" in far and "Gray-market" in far
    # Jakarta -> Bandung in 45 minutes is just over the 120 km/h limit.
    assert any("Impossible travel" in r for r in reasons[unit(1, 5)])
    # The same trip over 3 hours is normal and must NOT be flagged.
    assert unit(1, 6) not in reasons


def test_gray_market_and_repeat_scan_cases(client: TestClient, seeded: dict) -> None:
    reasons = reasons_by_serial(client)
    for number in (1, 2):
        assert any("Gray-market" in r for r in reasons[unit(2, number)])
    repeats = [r for r in reasons[unit(2, 3)] if "Scan berulang" in r]
    assert len(repeats) == 2  # the 6th and 7th check inside 24 hours


def test_leakage_report_matches_seed(client: TestClient, seeded: dict) -> None:
    jakarta = client.get(f"/distributors/{seeded['distributors']['jkt']}/leakage-report").json()
    assert (jakarta["scanned_units"], jakarta["leaked_units"]) == (12, 4)
    surabaya = client.get(f"/distributors/{seeded['distributors']['sby']}/leakage-report").json()
    assert surabaya["leaked_units"] == 0


def test_every_scan_result_is_present(client: TestClient, seeded: dict) -> None:
    for result in ("ACCEPTED", "REJECTED", "SUSPICIOUS", "UNKNOWN"):
        assert client.get(f"/scan-events?result={result}").json()["total"] > 0, result


def test_every_order_status_is_present(client: TestClient, seeded: dict) -> None:
    for status in ("CREATED", "PAID", "ALLOCATED", "FULFILLED", "CANCELLED", "EXPIRED", "NEEDS_COMPENSATION"):
        assert client.get(f"/orders?status={status}").json()["total"] >= 1, status
    assert len(client.get("/admin/orders/needs-compensation").json()) == 3  # 2 split-brain + 1 auto-restore candidate


def test_loyalty_cases(client: TestClient, seeded: dict) -> None:
    def claims(account: str) -> int:
        return client.get(f"/loyalty/claims?account_id={account}&limit=100").json()["total"]

    assert claims("pembeli-001") == 2
    assert client.get("/loyalty/accounts/pembeli-001/points").json()["points"] == 20
    assert claims("pembeli-spam") == 10  # the 11th was refused by the rate limit
    assert claims("pembeli-004") == 0  # lost the race for a code already claimed
    assert claims("pembeli-005") == 0  # claim held for review
    assert claims("pelaku-001") == 0  # claimed before the cashier sold it


def test_pos_cases(client: TestClient, seeded: dict) -> None:
    flagged = client.get("/pos/transactions?conflict_flag=true").json()
    assert flagged["total"] == 4  # forged serial, serial already sold, split-brain, lost D2C order
    notes = " ".join(t["conflict_note"] for t in flagged["items"])
    assert "tanda tangan QR tidak valid" in notes
    assert "SOLD -> SOLD" in notes
    assert "perlu kompensasi" in notes
    # One conflict is already reviewed; the other two are waiting in the queue.
    assert client.get("/pos/transactions?conflict_flag=true&resolved=false").json()["total"] == 3
    assert client.get("/pos/transactions?conflict_flag=true&resolved=true").json()["total"] == 1
    # The split-brain transaction points at both online orders it defeated.
    split = next(
        t for t in flagged["items"]
        if "perlu kompensasi" in t["conflict_note"] and t["outlet_name"] == "Gerai Pondok Indah"
    )
    assert len(client.get(f"/pos/transactions/{split['id']}/orders").json()) == 2
    # The clean serial sale really moved the unit to SOLD.
    assert client.get(f"/serials/{unit(2, 7)}").json()["serial"]["status"] == "SOLD"


def test_stock_alerts_and_invariants(client: TestClient, seeded: dict) -> None:
    alerts = client.get("/command-center/stock").json()["alerts"]
    kinds = {a["type"] for a in alerts}
    assert kinds == {"LOW_DAYS_OF_INVENTORY", "BELOW_MIN_STOCK"}
    # The alert the manual describes for Gerai Darmo must still be there.
    assert any("Gerai Darmo" in a["message"] and a["type"] == "LOW_DAYS_OF_INVENTORY" for a in alerts)
    assert any("Gerai Kelapa Gading" in a["message"] and a["type"] == "BELOW_MIN_STOCK" for a in alerts)

    rows = client.get("/inventory?limit=100").json()["items"]
    for row in rows:
        assert row["on_hand"] >= 0 and row["available"] >= 0, row
    by_name = {(r["location"]["name"], r["sku"]): r for r in rows}
    assert by_name[("Gerai Pondok Indah", "NUTRI-001")]["on_hand"] == 0  # split-brain, never negative
    assert by_name[("Gerai Kemang", "NUTRI-001")]["on_hand"] == 1  # untouched, the manual uses it
    assert by_name[("Gudang Flash Sale", "NUTRI-001")]["on_hand"] == 10


def test_auto_restore_scenario_works_as_the_manual_describes(client: TestClient, seeded: dict) -> None:
    waiting = [o for o in client.get("/admin/orders/needs-compensation").json() if o["channel"] == "D2C"
               and any(i["location_id"] == seeded["locations"]["gerai_bintaro"] for i in o["items"])]
    assert len(waiting) == 1
    marketplace = next(
        o for o in client.get("/orders?channel=MARKETPLACE&status=PAID&limit=100").json()["items"]
        if o["total_qty"] == 2
    )

    resp = client.post(f"/orders/{marketplace['id']}/cancel").json()

    assert resp["restored_order_ids"] == [waiting[0]["id"]]
    assert client.get(f"/orders/{waiting[0]['id']}").json()["status"] == "PAID"
