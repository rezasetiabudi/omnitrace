"""Sample data. Run: python -m scripts.seed --reset

--reset drops ALL tables and recreates them. Without the flag, seed refuses
to run if the database already has data, so real data is not wiped by accident.
"""

import sys
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app import models  # noqa: F401
from app.db import Base, SessionLocal, engine
from app.models import Distributor, Inventory, Location, PosTransaction
from app.serial import service as serial_service
from scripts.seed_scenarios import seed_scenarios

SKU = "NUTRI-001"
BATCH_ID = "B2026001"

# key -> (name, type, region, on_hand, min_stock, units sold in the last 7 days)
LOCATIONS = {
    "gudang_pusat": ("Gudang Pusat", "WAREHOUSE", "JKT", 500, 100, 0),
    "hub_sby": ("Hub Surabaya", "HUB", "SBY", 120, 50, 0),
    "gerai_sudirman": ("Gerai Sudirman", "OUTLET", "JKT", 40, 10, 35),
    "gerai_darmo": ("Gerai Darmo", "OUTLET", "SBY", 25, 10, 30),  # DOI ~5.8 days -> alert
    "gerai_kemang": ("Gerai Kemang", "OUTLET", "JKT", 1, 0, 0),  # last unit (split-brain)
    "gudang_flash": ("Gudang Flash Sale", "WAREHOUSE", "JKT", 10, 0, 0),  # stock of 10 (oversell)
}


def seed(db) -> dict:
    now = datetime.now(timezone.utc)
    ids: dict = {"locations": {}, "distributors": {}}

    for key, (name, type_, region, on_hand, min_stock, sold) in LOCATIONS.items():
        loc = Location(name=name, type=type_, region_code=region)
        db.add(loc)
        db.flush()
        db.add(Inventory(sku=SKU, location_id=loc.id, on_hand=on_hand, min_stock=min_stock))
        if sold:
            # Sales history goes straight into the table (not via sync) so stock is not reduced.
            db.add(PosTransaction(
                client_txn_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"omnitrace-seed/history-{key}")), outlet_id=loc.id,
                items=[{"sku": SKU, "qty": sold}],
                occurred_at=now - timedelta(days=3),
            ))
        ids["locations"][key] = loc.id

    for key, name, region in (("jkt", "PT Distribusi Jakarta", "JKT"), ("sby", "PT Distribusi Surabaya", "SBY")):
        dist = Distributor(name=name, region_code=region)
        db.add(dist)
        db.flush()
        ids["distributors"][key] = dist.id
    db.commit()

    serial_service.create_batch(db, BATCH_ID, SKU, "Pabrik Cikarang")
    serial_service.generate_serials(db, BATCH_ID, pallets=2, cartons_per_pallet=2, units_per_carton=5)
    return ids


def main() -> None:
    if "--reset" in sys.argv:
        Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        if db.scalars(select(Location.id).limit(1)).first() is not None:
            sys.exit("Database sudah berisi data. Jalankan dengan --reset untuk menimpa.")
        ids = seed(db)
        scenarios = seed_scenarios(db, ids)
    print("Seed selesai:", ids)
    print("Data skenario:", scenarios)


if __name__ == "__main__":
    main()
