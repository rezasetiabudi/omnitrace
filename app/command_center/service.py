"""Unified stock view + runout alerts + distribution anomaly alerts."""

from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.command_center import config as cfg
from app.command_center import repository as repo
from app.serial import anomaly
from app.serial import repository as serial_repo
from app.stock.service import available_to_promise


def stock_overview(db: Session, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    sold = repo.units_sold_since(db, now - timedelta(days=cfg.SALES_WINDOW_DAYS))

    locations, alerts, totals = [], [], {}
    for inv, loc in repo.list_stock_rows(db):
        atp = available_to_promise(inv)
        avg_daily = sold.get((loc.id, inv.sku), 0) / cfg.SALES_WINDOW_DAYS
        # With no sales DOI is undefined (not a "safe infinity").
        doi = round(inv.on_hand / avg_daily, 1) if avg_daily > 0 else None

        where = f"{inv.sku} @ {loc.name}"
        if atp < inv.min_stock:
            alerts.append({
                "type": "BELOW_MIN_STOCK", "location_id": loc.id, "sku": inv.sku,
                "message": f"{where}: ATP {atp} di bawah minimum {inv.min_stock}",
            })
        if doi is not None and doi < cfg.DOI_ALERT_DAYS:
            alerts.append({
                "type": "LOW_DAYS_OF_INVENTORY", "location_id": loc.id, "sku": inv.sku,
                "message": f"{where}: stok habis dalam ~{doi} hari (batas {cfg.DOI_ALERT_DAYS:g})",
            })

        locations.append({
            "location_id": loc.id, "location": loc.name, "type": loc.type,
            "region_code": loc.region_code, "sku": inv.sku,
            "on_hand": inv.on_hand, "reserved": inv.reserved,
            "quarantine": inv.quarantine, "atp": atp, "min_stock": inv.min_stock,
            "avg_daily_sales": round(avg_daily, 2), "days_of_inventory": doi,
        })
        total = totals.setdefault(inv.sku, {"on_hand": 0, "reserved": 0, "quarantine": 0, "atp": 0})
        total["on_hand"] += inv.on_hand
        total["reserved"] += inv.reserved
        total["quarantine"] += inv.quarantine
        total["atp"] += atp

    return {
        "locations": locations,
        "totals_by_sku": totals,
        "alerts": alerts,
        "distribution_anomalies": {
            "recent": anomaly.list_anomalies(db)[: cfg.RECENT_ANOMALY_LIMIT],
            "leakage_by_distributor": [
                anomaly.leakage_report(db, d.id) for d in serial_repo.list_distributors(db)
            ],
        },
    }
