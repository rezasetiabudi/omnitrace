from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.models import Distributor, Inventory, Location, PosTransaction

SKU = "NUTRI-001"


def add_location_with_stock(name: str, on_hand: int, min_stock: int = 0, sold_last_7d: int = 0) -> int:
    with SessionLocal() as db:
        loc = Location(name=name, type="OUTLET", region_code="JKT")
        db.add(loc)
        db.flush()
        db.add(Inventory(sku=SKU, location_id=loc.id, on_hand=on_hand, min_stock=min_stock))
        if sold_last_7d:
            db.add(PosTransaction(
                client_txn_id=f"hist-{name}", outlet_id=loc.id,
                items=[{"sku": SKU, "qty": sold_last_7d}],
                occurred_at=datetime.now(timezone.utc) - timedelta(days=2),
            ))
        db.commit()
        return loc.id


def row_for(data: dict, location_id: int) -> dict:
    return next(r for r in data["locations"] if r["location_id"] == location_id)


def test_days_of_inventory_and_runout_alert(client: TestClient) -> None:
    fast = add_location_with_stock("Fast", on_hand=25, sold_last_7d=35)  # 5/day -> DOI 5
    slow = add_location_with_stock("Slow", on_hand=100, sold_last_7d=7)  # 1/day -> DOI 100

    data = client.get("/command-center/stock").json()

    assert row_for(data, fast)["avg_daily_sales"] == 5.0
    assert row_for(data, fast)["days_of_inventory"] == 5.0
    assert row_for(data, slow)["days_of_inventory"] == 100.0
    alerts = [(a["type"], a["location_id"]) for a in data["alerts"]]
    assert ("LOW_DAYS_OF_INVENTORY", fast) in alerts
    assert ("LOW_DAYS_OF_INVENTORY", slow) not in alerts


def test_below_min_stock_alert_uses_atp(client: TestClient) -> None:
    loc = add_location_with_stock("Gerai", on_hand=12, min_stock=10)
    client.post(
        "/orders", headers={"Idempotency-Key": "k1"},
        json={"channel": "D2C", "items": [{"sku": SKU, "location_id": loc, "qty": 5}]},
    )  # on_hand 12 but ATP is only 7 < 10

    data = client.get("/command-center/stock").json()

    assert row_for(data, loc)["atp"] == 7
    assert ("BELOW_MIN_STOCK", loc) in [(a["type"], a["location_id"]) for a in data["alerts"]]


def test_no_sales_means_no_doi_and_no_doi_alert(client: TestClient) -> None:
    loc = add_location_with_stock("Sepi", on_hand=3)
    data = client.get("/command-center/stock").json()
    assert row_for(data, loc)["days_of_inventory"] is None
    assert data["alerts"] == []


def test_totals_and_distribution_anomalies_included(client: TestClient) -> None:
    add_location_with_stock("A", on_hand=10)
    add_location_with_stock("B", on_hand=5)
    with SessionLocal() as db:
        db.add(Distributor(name="Dist JKT", region_code="JKT"))
        db.commit()

    data = client.get("/command-center/stock").json()

    assert data["totals_by_sku"][SKU]["on_hand"] == 15
    assert data["distribution_anomalies"]["recent"] == []
    assert data["distribution_anomalies"]["leakage_by_distributor"][0]["leakage_pct"] == 0.0


def test_doi_uses_on_hand_not_atp(client: TestClient) -> None:
    """Reserved stock is still physically on the shelf, so it counts for DOI (D-17)."""
    loc = add_location_with_stock("Reserved", on_hand=20, sold_last_7d=14)  # 2/day
    client.post(
        "/orders", headers={"Idempotency-Key": "k-doi"},
        json={"channel": "D2C", "items": [{"sku": SKU, "location_id": loc, "qty": 5}]},
    )  # ATP = 15, on_hand = 20

    row = row_for(client.get("/command-center/stock").json(), loc)

    assert row["atp"] == 15
    assert row["days_of_inventory"] == 10.0  # 20 / 2, not 15 / 2 = 7.5
