"""Scenario data for the UI and manual walkthroughs.

Why this is separate from seed.py: scripts/demo.py calls seed() and then asserts
on exact numbers, so the base data must not change. This module only ADDS rows
(new locations, SKU, batches, orders, scans) and is called from seed.main().

Everything goes through the real services, never raw INSERTs into serial or
stock tables, so the data is what the system would produce itself.
"""

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import DomainError
from app.loyalty import service as loyalty_service
from app.loyalty.service import ClaimInput
from app.models import Inventory, Location, Order, PosTransaction
from app.pos import service as pos_service
from app.pos.service import PosItem, PosTxn
from app.serial import service as serial_service
from app.serial import signing
from app.serial.service import ScanInput
from app.stock import service as stock_service
from app.stock.service import ItemRequest

SKU = "NUTRI-001"
SKU_2 = "NUTRI-002"

# (lat, lng, region_code). Bandung has no region on purpose: it is used to show
# the speed rule alone, without also triggering the gray-market rule.
JAKARTA = (-6.2088, 106.8456, "JKT")
SURABAYA = (-7.2575, 112.7521, "SBY")
BANDUNG = (-6.9175, 107.6191, None)


def _uid(name: str) -> str:
    """UUID-shaped key, the same format the UI generates for new orders and POS sync.

    uuid5 (not uuid4) keeps the seed deterministic: the same name always gives
    the same id.
    """
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"omnitrace-seed/{name}"))


def seed_scenarios(db: Session, ids: dict) -> dict:
    now = datetime.now(timezone.utc)
    loc = ids["locations"]
    jkt, sby = ids["distributors"]["jkt"], ids["distributors"]["sby"]
    rejected: list[str] = []  # rejections that are expected, kept for the summary

    extra = _add_stock(db, loc, now)
    loc.update(extra)
    _seed_orders(db, loc)
    batch_ids = {
        "scan_cases": _seed_scan_cases(db, jkt, now, rejected),
        "loyalty_rate_limit": _seed_rate_limit_batch(db, sby, now, rejected),
    }
    pos_results = _seed_pos(db, loc, now)
    _seed_split_brain(db, loc, now)
    _seed_auto_restore(db, loc, now)
    return {"batches": batch_ids, "pos": pos_results, "expected_rejections": len(rejected)}


# --- stock -----------------------------------------------------------------


def _add_stock(db: Session, loc: dict, now: datetime) -> dict:
    # A second SKU so the SKU filter and multi-item orders have something to show.
    db.add_all([
        Inventory(sku=SKU_2, location_id=loc["gudang_pusat"], on_hand=200, min_stock=50),
        Inventory(sku=SKU_2, location_id=loc["hub_sby"], on_hand=60, min_stock=30),
        # 8 on hand, 14 sold in 7 days -> DOI 4 days: LOW_DAYS_OF_INVENTORY and BELOW_MIN_STOCK.
        # online_buffer=2: online orders may take at most 6 of the 8, two stay for walk-in buyers.
        Inventory(sku=SKU_2, location_id=loc["gerai_sudirman"], on_hand=8, min_stock=10, online_buffer=2),
    ])
    db.add(PosTransaction(
        client_txn_id=_uid("history-sudirman-nutri2"), outlet_id=loc["gerai_sudirman"],
        items=[{"sku": SKU_2, "qty": 14}], occurred_at=now - timedelta(days=3),
    ))

    # Quarantine pushes ATP (12 - 5 = 7) under min_stock (10): BELOW_MIN_STOCK alert.
    kelapa_gading = Location(name="Gerai Kelapa Gading", type="OUTLET", region_code="JKT")
    # Split-brain is staged here with 2 units (see _seed_split_brain).
    pondok_indah = Location(name="Gerai Pondok Indah", type="OUTLET", region_code="JKT")
    # Auto-restore is staged here with 3 units (see _seed_auto_restore).
    bintaro = Location(name="Gerai Bintaro", type="OUTLET", region_code="JKT")
    db.add_all([kelapa_gading, pondok_indah, bintaro])
    db.flush()
    db.add_all([
        Inventory(sku=SKU, location_id=kelapa_gading.id, on_hand=12, min_stock=10),
        Inventory(sku=SKU, location_id=pondok_indah.id, on_hand=2, min_stock=1),
        Inventory(sku=SKU, location_id=bintaro.id, on_hand=3, min_stock=0),
    ])
    db.commit()

    stock_service.quarantine(db, SKU, kelapa_gading.id, 5)
    stock_service.quarantine(db, SKU, loc["hub_sby"], 5)  # damaged pallet corner
    return {
        "gerai_kelapa_gading": kelapa_gading.id,
        "gerai_pondok_indah": pondok_indah.id,
        "gerai_bintaro": bintaro.id,
    }


def _seed_orders(db: Session, loc: dict) -> None:
    """One order per lifecycle status, so every filter and button has data."""
    def make(key: str, channel: str, items: list[ItemRequest]) -> Order:
        order, _ = stock_service.create_order(db, _uid(f"order-{key}"), channel, items)
        return order

    def advance(order: Order, *path: str) -> None:
        for target in path:
            stock_service.transition_order(db, order.id, target)

    gp, hub = loc["gudang_pusat"], loc["hub_sby"]

    advance(make("fulfilled", "D2C", [ItemRequest(SKU, gp, 3)]), "PAID", "ALLOCATED", "FULFILLED")
    advance(
        make("allocated", "MARKETPLACE", [ItemRequest(SKU, gp, 2), ItemRequest(SKU_2, gp, 1)]),
        "PAID", "ALLOCATED",
    )
    advance(make("paid", "D2C", [ItemRequest(SKU, hub, 1)]), "PAID")
    make("created", "D2C", [ItemRequest(SKU, hub, 2)])  # stays CREATED on purpose
    advance(make("cancelled", "MARKETPLACE", [ItemRequest(SKU_2, gp, 1)]), "CANCELLED")

    # An order that missed its payment window; the sweep releases its stock.
    stale = make("expired", "D2C", [ItemRequest(SKU, gp, 1)])
    stale = db.get(Order, stale.id)
    stale.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
    db.commit()
    stock_service.expire_stale_orders(db)


# --- serial scenarios --------------------------------------------------------


def _scan(db, code, source, target, at, geo=None, distributor_id=None):
    lat, lng, region = geo or (None, None, None)
    scan = ScanInput(
        qr=signing.sign(code), source=source, lat=lat, lng=lng,
        region_code=region, actor=f"seed-{source.lower()}", scanned_at=at,
    )
    try:
        serial_service.transition_serial(db, scan, target, distributor_id)
    except DomainError as exc:
        return str(exc)
    return None


def _verify(db, code, geo=None, qr=None):
    lat, lng, region = geo or (None, None, None)
    scan = ScanInput(qr=qr or signing.sign(code), source="CONSUMER", lat=lat, lng=lng, region_code=region)
    return serial_service.verify_for_consumer(db, scan)


def _claim(db, code, account, geo=None):
    lat, lng, region = geo or (None, None, None)
    claim = ClaimInput(qr=signing.sign(code), account_id=account, lat=lat, lng=lng, region_code=region)
    try:
        loyalty_service.claim_points(db, claim)
    except DomainError as exc:
        return str(exc)
    return None


def _seed_scan_cases(db: Session, jkt: int, now: datetime, rejected: list[str]) -> str:
    """Batch B2026002: 1 pallet, 2 cartons, 7 units each, all allocated to Jakarta."""
    batch = "B2026002"
    serial_service.create_batch(db, batch, SKU, "Pabrik Cikarang")
    serial_service.generate_serials(db, batch, pallets=1, cartons_per_pallet=2, units_per_carton=7)

    pallet = f"{batch}-P001"
    _scan(db, pallet, "WAREHOUSE", "IN_WAREHOUSE", now - timedelta(days=2), JAKARTA)
    _scan(db, pallet, "DISTRIBUTOR", "DISTRIBUTED", now - timedelta(days=1), JAKARTA, jkt)

    def unit(carton: int, number: int) -> str:
        return f"{batch}-P001-C{carton:03d}-U{number:04d}"

    def sell(code: str, ago: timedelta, geo=JAKARTA) -> None:
        _scan(db, code, "CASHIER", "SOLD", now - ago, geo)

    # Normal flow: sold in the allocated region, verified, claimed.
    for number, hours in ((1, 20), (2, 19), (3, 18)):
        sell(unit(1, number), timedelta(hours=hours))
    _verify(db, unit(1, 1), JAKARTA)
    _claim(db, unit(1, 1), "pembeli-001")
    _claim(db, unit(1, 2), "pembeli-001")  # same account, second unit: 20 points total
    # U0003 stays SOLD and unclaimed. Going backwards is rejected and kept as audit evidence.
    rejected.append(_scan(db, unit(1, 3), "WAREHOUSE", "IN_WAREHOUSE", now - timedelta(hours=17), JAKARTA))

    # Impossible travel + gray-market: sold in Jakarta 60 min ago, verified in Surabaya
    # now (~663 km, about 660 km/h) and the unit belongs to the Jakarta distributor.
    sell(unit(1, 4), timedelta(minutes=60))
    _verify(db, unit(1, 4), SURABAYA)

    # Speed rule alone: ~117 km Jakarta -> Bandung in 45 min is ~156 km/h, over the 120 km/h limit.
    sell(unit(1, 5), timedelta(minutes=45))
    _verify(db, unit(1, 5), BANDUNG)

    # Near miss: the same trip over 3 hours is ~39 km/h, so it is NOT flagged.
    sell(unit(1, 6), timedelta(hours=3))
    _verify(db, unit(1, 6), BANDUNG)

    # U0007 stays DISTRIBUTED: stock that is still unsold.

    # Gray-market: allocated to Jakarta but sold at the Surabaya cashier.
    sell(unit(2, 1), timedelta(hours=5), SURABAYA)
    sell(unit(2, 2), timedelta(hours=4), SURABAYA)

    # Repeat scan: the 6th and 7th consumer checks inside 24 hours are flagged.
    sell(unit(2, 3), timedelta(hours=10))
    for _ in range(7):
        _verify(db, unit(2, 3))

    # Loyalty claim held: sold in Jakarta 30 min ago, claimed from Surabaya.
    sell(unit(2, 4), timedelta(minutes=30))
    rejected.append(_claim(db, unit(2, 4), "pembeli-005", SURABAYA))

    # Claim before the cashier sold it (status DISTRIBUTED).
    rejected.append(_claim(db, unit(2, 5), "pelaku-001"))

    # Two accounts race for one code: the second one is refused.
    sell(unit(2, 6), timedelta(hours=8))
    _claim(db, unit(2, 6), "pembeli-003")
    rejected.append(_claim(db, unit(2, 6), "pembeli-004"))

    # U2-0007 is sold later through POS sync (_seed_pos).

    # Codes the system must not trust.
    unknown = "B2026999-P001-C001-U0001"
    rejected.append(_scan(db, unknown, "CASHIER", "SOLD", now, JAKARTA))  # valid signature, not registered
    _verify(db, unknown)
    _verify(db, unit(1, 1), qr=f"{unit(1, 1)}.0000000000000000")  # forged signature
    return batch


def _seed_rate_limit_batch(db: Session, sby: int, now: datetime, rejected: list[str]) -> str:
    """Batch B2026003: 12 units sold in Surabaya. One account claims 10, the 11th is refused."""
    batch = "B2026003"
    serial_service.create_batch(db, batch, SKU, "Pabrik Cikarang")
    serial_service.generate_serials(db, batch, pallets=1, cartons_per_pallet=1, units_per_carton=12)

    pallet, carton = f"{batch}-P001", f"{batch}-P001-C001"
    _scan(db, pallet, "WAREHOUSE", "IN_WAREHOUSE", now - timedelta(days=3), SURABAYA)
    _scan(db, pallet, "DISTRIBUTOR", "DISTRIBUTED", now - timedelta(days=2), SURABAYA, sby)
    # One carton scan sells all 12 units (cascade).
    _scan(db, carton, "CASHIER", "SOLD", now - timedelta(days=1), SURABAYA)

    for number in range(1, 11):
        _claim(db, f"{carton}-U{number:04d}", "pembeli-spam")
    rejected.append(_claim(db, f"{carton}-U0011", "pembeli-spam"))  # over 10 claims in 24h
    return batch


# --- POS ---------------------------------------------------------------------


def _seed_pos(db: Session, loc: dict, now: datetime) -> dict:
    outlet = loc["gerai_sudirman"]
    forged = "B2026002-P001-C002-U0001.0000000000000000"
    sold_already = signing.sign("B2026002-P001-C001-U0003")  # SOLD earlier by the cashier scan
    serial_sale = signing.sign("B2026002-P001-C002-U0007")  # still DISTRIBUTED: a clean serial sale

    def txn(key: str, hours_ago: int, *items: PosItem) -> PosTxn:
        return PosTxn(_uid(f"pos-{key}"), now - timedelta(hours=hours_ago), list(items))

    plain = txn("plain", 6, PosItem(SKU, 2), PosItem(SKU_2, 1))
    batch = [
        plain,
        txn("serial-ok", 5, PosItem(SKU, 1, serial_sale)),
        txn("serial-forged", 4, PosItem(SKU, 1, forged)),
        txn("serial-resold", 3, PosItem(SKU, 1, sold_already)),
    ]
    results = pos_service.sync_batch(db, outlet, batch)
    # The device retries the same transaction after a network drop: DUPLICATE, stock unchanged.
    results += pos_service.sync_batch(db, outlet, [plain])

    # One conflict is already reviewed, so both the "needs review" and "reviewed"
    # states can be seen in the POS list.
    resold = db.scalars(
        select(PosTransaction).where(PosTransaction.client_txn_id == _uid("pos-serial-resold"))
    ).one()
    pos_service.resolve_transaction(db, resold.id, "Kasir salah scan, barang sudah dicek manual")
    return {"statuses": [r["status"] for r in results]}


def _seed_split_brain(db: Session, loc: dict, now: datetime) -> None:
    """Two online orders reserve the last 2 units, then the offline cashier sells both.

    The unpaid order is sacrificed first, then the paid one: both end up
    NEEDS_COMPENSATION and the outlet stock lands on 0, never negative.
    """
    outlet = loc["gerai_pondok_indah"]
    stock_service.create_order(db, _uid("split-unpaid"), "D2C", [ItemRequest(SKU, outlet, 1)])
    paid, _ = stock_service.create_order(db, _uid("split-paid"), "MARKETPLACE", [ItemRequest(SKU, outlet, 1)])
    stock_service.transition_order(db, paid.id, "PAID")

    sale = PosTxn(_uid("pos-split-brain"), now - timedelta(minutes=20), [PosItem(SKU, 2)])
    pos_service.sync_batch(db, outlet, [sale])


def _seed_auto_restore(db: Session, loc: dict, now: datetime) -> None:
    """A D2C order loses to a cashier sale, but a marketplace order still holds stock.

    Outlet has 3 units: marketplace (2, older) and D2C (1, newer) are both paid.
    The cashier sells 1 and the newest order, the D2C one, is sacrificed.
    Cancelling the marketplace order (Order menu) frees 2 units and the D2C
    order is put back to PAID automatically.
    """
    outlet = loc["gerai_bintaro"]
    marketplace, _ = stock_service.create_order(db, _uid("restore-marketplace"), "MARKETPLACE", [ItemRequest(SKU, outlet, 2)])
    stock_service.transition_order(db, marketplace.id, "PAID")
    d2c, _ = stock_service.create_order(db, _uid("restore-d2c"), "D2C", [ItemRequest(SKU, outlet, 1)])
    stock_service.transition_order(db, d2c.id, "PAID")

    sale = PosTxn(_uid("pos-restore"), now - timedelta(minutes=10), [PosItem(SKU, 1)])
    pos_service.sync_batch(db, outlet, [sale])

