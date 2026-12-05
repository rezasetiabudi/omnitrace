"""Read-only list endpoints for the UI: filters, pagination, traceability detail."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, func, select

from app.db import SessionLocal, engine
from app.models import (
    Batch, Distributor, Inventory, Location, LoyaltyClaim, Order, OrderItem,
    PosTransaction, ScanEvent, SerialUnit,
)
from app.serial import service as serial_service
from app.serial.signing import sign

NOW = datetime.now(timezone.utc).replace(microsecond=0)
ORDER_STATUSES = ["CREATED", "PAID", "ALLOCATED", "FULFILLED", "CANCELLED"]
ORDER_CHANNELS = ["D2C", "MARKETPLACE", "POS"]
PAGINATED = ["/inventory", "/orders", "/batches", "/serials", "/scan-events", "/pos/transactions", "/loyalty/claims"]


def get(client: TestClient, path: str, **params) -> dict:
    resp = client.get(path, params=params)
    assert resp.status_code == 200, resp.text
    return resp.json()


def ids(body: dict, key: str = "id") -> list:
    return [item[key] for item in body["items"]]


@pytest.fixture
def world(client: TestClient) -> SimpleNamespace:
    w = SimpleNamespace()
    with SessionLocal() as db:
        locs = {
            "wh": Location(name="Gudang Pusat", type="WAREHOUSE", region_code="JKT"),
            "hub": Location(name="Hub Surabaya", type="HUB", region_code="SBY"),
            "out1": Location(name="Gerai Sudirman", type="OUTLET", region_code="JKT"),
            "out2": Location(name="Gerai Darmo", type="OUTLET", region_code="SBY"),
        }
        db.add_all(locs.values())
        d1 = Distributor(name="Dist JKT", region_code="JKT")
        d2 = Distributor(name="Dist SBY", region_code="SBY")
        db.add_all([d1, d2])
        db.flush()
        # out1: on_hand 5 < min 10 -> low. out2: on_hand 20 but 15 reserved -> available 5 < 10 -> low.
        db.add_all([
            Inventory(sku="NUTRI-001", location_id=locs["wh"].id, on_hand=100, min_stock=10),
            Inventory(sku="NUTRI-001", location_id=locs["hub"].id, on_hand=50, min_stock=10),
            Inventory(sku="NUTRI-001", location_id=locs["out1"].id, on_hand=5, min_stock=10),
            Inventory(sku="NUTRI-001", location_id=locs["out2"].id, on_hand=20, reserved=15, min_stock=10),
            Inventory(sku="OTHER-9", location_id=locs["wh"].id, on_hand=30, min_stock=5),
        ])
        db.commit()
        w.loc = {k: v.id for k, v in locs.items()}
        w.d1, w.d2 = d1.id, d2.id

        # Orders: 25 deterministic rows, one per hour, so ordering and windows are checkable.
        w.orders = {}
        start = NOW - timedelta(days=3)
        for i in range(25):
            created = start + timedelta(hours=i)
            order = Order(
                channel=ORDER_CHANNELS[i % 3], status=ORDER_STATUSES[i % 5],
                idempotency_key=f"seed-{i}", created_at=created,
                expires_at=created + timedelta(minutes=15),
            )
            db.add(order)
            db.flush()
            lines = [("OTHER-9", 5)] if i % 4 == 0 else [("NUTRI-001", j + 1) for j in range((i % 3) + 1)]
            for sku, qty in lines:
                db.add(OrderItem(order_id=order.id, sku=sku, location_id=locs["wh"].id, qty=qty))
            w.orders[order.id] = {
                "channel": order.channel, "status": order.status, "created_at": created,
                "skus": {s for s, _ in lines}, "item_count": len(lines), "total_qty": sum(q for _, q in lines),
            }
        db.commit()

        # Batches: B1 and B2 with serials, B3 only known as a SKU.
        serial_service.create_batch(db, "B1", "NUTRI-001", "Cikarang")
        serial_service.generate_serials(db, "B1", 1, 2, 3)  # 1 pallet + 2 cartons + 6 units
        serial_service.create_batch(db, "B2", "OTHER-9", "Cikarang")
        serial_service.generate_serials(db, "B2", 1, 1, 2)  # 1 + 1 + 2
        serial_service.create_batch(db, "B3", "ONLY-IN-BATCH", "Cikarang")

        # POS transactions: 25, alternating outlets, every 5th conflicted.
        w.pos = {}
        for i in range(25):
            outlet = locs["out1"] if i % 2 == 0 else locs["out2"]
            txn = PosTransaction(
                client_txn_id=f"txn-{i:04d}-xxxx", outlet_id=outlet.id,
                items=[{"sku": "NUTRI-001", "qty": 1}], occurred_at=start + timedelta(hours=i),
                conflict_flag=(i % 5 == 0), conflict_note="x" if i % 5 == 0 else None,
            )
            db.add(txn)
            db.flush()
            w.pos[txn.id] = {"outlet": outlet.id, "conflict": txn.conflict_flag, "occurred_at": txn.occurred_at}

        # Scan events: 25 direct rows on a serial nobody else touches.
        results = ["ACCEPTED", "REJECTED", "SUSPICIOUS", "UNKNOWN"]
        sources = ["CONSUMER", "CASHIER"]
        regions = ["JKT", "SBY", None]
        w.scans = []
        for i in range(25):
            ev = ScanEvent(
                serial_code="B2-P001-C001-U0002", scanned_at=NOW - timedelta(hours=1, minutes=i),
                source=sources[i % 2], result=results[i % 4], region_code=regions[i % 3], actor=f"a{i}",
            )
            db.add(ev)
            w.scans.append(ev)
        db.commit()
        w.scan_meta = [(e.id, e.result, e.source, e.region_code, e.scanned_at) for e in w.scans]

    # Move B1 through the real API so scan_events / allocation come from real flows.
    def scan(code, source, target, **extra):
        resp = client.post("/scan", json={"qr": sign(code), "source": source, "target_status": target, **extra})
        assert resp.status_code == 200, resp.text

    scan("B1-P001", "WAREHOUSE", "IN_WAREHOUSE")
    scan("B1-P001", "DISTRIBUTOR", "DISTRIBUTED", distributor_id=w.d1)
    scan("B1-P001-C001-U0001", "CASHIER", "SOLD")

    # Loyalty claims: 8 rows (all unit-level serials), two accounts.
    with SessionLocal() as db:
        units = list(db.scalars(select(SerialUnit.code).where(SerialUnit.level == "UNIT").order_by(SerialUnit.code)))
        w.claims = {}
        for i, code in enumerate(units):
            claim = LoyaltyClaim(
                serial_code=code, account_id="acc-A" if i % 2 == 0 else "acc-B", points=10,
                claimed_at=NOW - timedelta(minutes=i),
            )
            db.add(claim)
            db.flush()
            w.claims[claim.id] = {"serial": code, "account": claim.account_id}
        db.commit()
    return w


# --- contract: pagination ------------------------------------------------

@pytest.mark.parametrize("path", PAGINATED)
def test_limit_above_100_is_422(client, world, path) -> None:
    assert client.get(path, params={"limit": 101}).status_code == 422
    assert client.get(path, params={"limit": 100}).status_code == 200


@pytest.mark.parametrize("path", PAGINATED)
@pytest.mark.parametrize("params", [{"limit": 0}, {"offset": -1}, {"limit": "abc"}])
def test_bad_page_params_are_422(client, world, path, params) -> None:
    assert client.get(path, params=params).status_code == 422


@pytest.mark.parametrize(
    "path,key,page_size",
    [
        ("/inventory", "id", 2), ("/orders", "id", 7), ("/batches", "id", 2), ("/serials", "code", 4),
        ("/scan-events", "id", 6), ("/pos/transactions", "id", 7), ("/loyalty/claims", "id", 3),
    ],
)
def test_pagination_has_no_gaps_or_duplicates(client, world, path, key, page_size) -> None:
    everything = get(client, path, limit=100)
    expected = ids(everything, key)
    assert everything["total"] == len(expected) > page_size  # genuinely multi-page

    seen, offset = [], 0
    while True:
        body = get(client, path, limit=page_size, offset=offset)
        assert (body["limit"], body["offset"], body["total"]) == (page_size, offset, everything["total"])
        if not body["items"]:
            break
        assert len(body["items"]) <= page_size
        seen += ids(body, key)
        offset += page_size
    assert seen == expected  # same order, nothing skipped, nothing repeated
    assert len(set(seen)) == len(seen)


@pytest.mark.parametrize("path", PAGINATED)
def test_offset_past_the_end_is_empty_but_total_is_kept(client, world, path) -> None:
    total = get(client, path)["total"]
    body = get(client, path, offset=10_000)
    assert (body["items"], body["total"]) == ([], total)


# --- master data ---------------------------------------------------------

def test_locations_filters(client, world) -> None:
    assert len(get_list(client, "/locations")) == 4
    assert {r["name"] for r in get_list(client, "/locations", type="OUTLET")} == {"Gerai Sudirman", "Gerai Darmo"}
    assert {r["name"] for r in get_list(client, "/locations", region_code="SBY")} == {"Hub Surabaya", "Gerai Darmo"}
    both = get_list(client, "/locations", type="OUTLET", region_code="SBY")
    assert [r["name"] for r in both] == ["Gerai Darmo"]
    assert client.get("/locations", params={"type": "SHOP"}).status_code == 422


def get_list(client: TestClient, path: str, **params) -> list:
    resp = client.get(path, params=params)
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_distributors_filter(client, world) -> None:
    assert len(get_list(client, "/distributors")) == 2
    assert [d["name"] for d in get_list(client, "/distributors", region_code="SBY")] == ["Dist SBY"]
    assert get_list(client, "/distributors", region_code="XXX") == []


def test_skus_are_distinct_sorted_and_include_batch_only_skus(client, world) -> None:
    assert get_list(client, "/skus") == ["NUTRI-001", "ONLY-IN-BATCH", "OTHER-9"]


# --- inventory -----------------------------------------------------------

def test_inventory_item_shape_and_available(client, world) -> None:
    row = next(i for i in get(client, "/inventory", location_id=world.loc["out2"])["items"])
    assert row["location"] == {"id": world.loc["out2"], "name": "Gerai Darmo", "type": "OUTLET", "region_code": "SBY"}
    assert (row["on_hand"], row["reserved"], row["quarantine"], row["available"], row["min_stock"]) == (20, 15, 0, 5, 10)


def test_inventory_filters(client, world) -> None:
    assert get(client, "/inventory")["total"] == 5
    assert get(client, "/inventory", sku="OTHER-9")["total"] == 1
    assert get(client, "/inventory", location_id=world.loc["wh"])["total"] == 2
    assert get(client, "/inventory", region_code="SBY")["total"] == 2  # hub + out2


def test_low_stock_uses_available_not_on_hand(client, world) -> None:
    low = get(client, "/inventory", low_stock="true")
    assert {i["location"]["name"] for i in low["items"]} == {"Gerai Sudirman", "Gerai Darmo"}
    assert all(i["available"] < i["min_stock"] for i in low["items"])
    ok = get(client, "/inventory", low_stock="false")
    assert ok["total"] == 3
    assert all(i["available"] >= i["min_stock"] for i in ok["items"])
    assert low["total"] + ok["total"] == get(client, "/inventory")["total"]


def test_low_stock_matches_command_center_alerts(client, world) -> None:
    alerts = {a["location_id"] for a in get(client, "/command-center/stock")["alerts"] if a["type"] == "BELOW_MIN_STOCK"}
    low = {i["location"]["id"] for i in get(client, "/inventory", low_stock="true")["items"]}
    assert alerts == low  # one definition of "available", two places


# --- orders --------------------------------------------------------------

def expected_orders(world, **cond) -> list[int]:
    keep = [
        oid for oid, o in world.orders.items()
        if all(f(o) for f in cond.values())
    ]
    return sorted(keep, key=lambda oid: (world.orders[oid]["created_at"], oid), reverse=True)


def test_orders_default_order_is_newest_first(client, world) -> None:
    got = ids(get(client, "/orders", limit=100))
    assert got == expected_orders(world)
    assert len(got) == 25


def test_orders_filters(client, world) -> None:
    for status in ORDER_STATUSES:
        body = get(client, "/orders", status=status, limit=100)
        assert ids(body) == expected_orders(world, s=lambda o, st=status: o["status"] == st)
        assert body["total"] == 5
    body = get(client, "/orders", channel="POS", limit=100)
    assert ids(body) == expected_orders(world, c=lambda o: o["channel"] == "POS")
    body = get(client, "/orders", status="PAID", channel="D2C", limit=100)
    assert ids(body) == expected_orders(world, s=lambda o: o["status"] == "PAID", c=lambda o: o["channel"] == "D2C")


def test_orders_sku_filter_matches_orders_having_that_sku(client, world) -> None:
    body = get(client, "/orders", sku="OTHER-9", limit=100)
    assert ids(body) == expected_orders(world, k=lambda o: "OTHER-9" in o["skus"])
    assert body["total"] == 7  # i = 0,4,8,...,24
    assert get(client, "/orders", sku="NOPE")["total"] == 0


def test_orders_date_window(client, world) -> None:
    lo = NOW - timedelta(days=3) + timedelta(hours=5)
    hi = NOW - timedelta(days=3) + timedelta(hours=9)
    body = get(client, "/orders", created_from=lo.isoformat(), created_to=hi.isoformat(), limit=100)
    assert ids(body) == expected_orders(world, w=lambda o: lo <= o["created_at"] <= hi)
    assert body["total"] == 5  # both ends inclusive
    # a naive timestamp from the UI is read as UTC
    naive = get(client, "/orders", created_from=lo.replace(tzinfo=None).isoformat(), limit=100)
    assert naive["total"] == len(expected_orders(world, w=lambda o: o["created_at"] >= lo))


def test_order_list_items_carry_aggregates_without_item_detail(client, world) -> None:
    for item in get(client, "/orders", limit=100)["items"]:
        assert "items" not in item
        want = world.orders[item["id"]]
        assert (item["item_count"], item["total_qty"]) == (want["item_count"], want["total_qty"])


def test_order_without_items_has_zero_aggregates(client, world) -> None:
    with SessionLocal() as db:
        empty = Order(channel="D2C", status="CREATED", idempotency_key="empty", expires_at=NOW)
        db.add(empty)
        db.commit()
        empty_id = empty.id
    row = next(i for i in get(client, "/orders", limit=100)["items"] if i["id"] == empty_id)
    assert (row["item_count"], row["total_qty"]) == (0, 0)


@pytest.mark.parametrize("params", [{"status": "BOGUS"}, {"channel": "FAX"}, {"created_from": "not-a-date"}])
def test_orders_invalid_filter_values_are_422(client, world, params) -> None:
    assert client.get("/orders", params=params).status_code == 422


# --- batches, serials, scan events ---------------------------------------

def test_batches_serial_counts_are_unit_level_and_zero_filled(client, world) -> None:
    by_id = {b["id"]: b for b in get(client, "/batches", limit=100)["items"]}
    assert by_id["B1"]["serial_counts"] == {
        "PRODUCED": 0, "IN_WAREHOUSE": 0, "DISTRIBUTED": 5, "SOLD": 1, "CLAIMED": 0,
    }  # 6 units; the pallet and cartons are not counted
    assert by_id["B2"]["serial_counts"]["PRODUCED"] == 2
    assert set(by_id["B3"]["serial_counts"].values()) == {0}  # no serials generated yet
    assert set(by_id["B1"]["serial_counts"]) == {"PRODUCED", "IN_WAREHOUSE", "DISTRIBUTED", "SOLD", "CLAIMED"}


def test_batches_filter_by_sku(client, world) -> None:
    body = get(client, "/batches", sku="OTHER-9")
    assert ids(body) == ["B2"]
    assert body["total"] == 1


def test_serials_filters(client, world) -> None:
    assert get(client, "/serials")["total"] == 13  # 9 + 4
    assert get(client, "/serials", batch_id="B2")["total"] == 4
    assert get(client, "/serials", level="PALLET")["total"] == 2
    assert get(client, "/serials", level="UNIT", status="SOLD")["total"] == 1
    assert get(client, "/serials", status="PRODUCED")["total"] == 4  # all of B2
    assert get(client, "/serials", allocated_distributor_id=world.d1)["total"] == 9  # whole B1 tree
    assert get(client, "/serials", allocated_distributor_id=world.d2)["total"] == 0
    kids = get(client, "/serials", parent_code="B1-P001-C001")
    assert ids(kids, "code") == [f"B1-P001-C001-U000{n}" for n in (1, 2, 3)]


def test_serials_code_prefix_and_wildcards_are_literal(client, world) -> None:
    assert get(client, "/serials", code_prefix="B1-P001-C001")["total"] == 4  # carton + 3 units
    assert get(client, "/serials", code_prefix="B")["total"] == 13
    assert get(client, "/serials", code_prefix="B%")["total"] == 0  # "%" is not a wildcard
    assert get(client, "/serials", code_prefix="B_-P001")["total"] == 0  # "_" is not a wildcard


def test_serials_order_is_updated_at_desc_then_code(client, world) -> None:
    items = get(client, "/serials", limit=100)["items"]
    keys = [(i["updated_at"], i["code"]) for i in items]
    stamps = [k[0] for k in keys]
    assert stamps == sorted(stamps, reverse=True)
    for same in {s for s in stamps}:  # ties are broken by code
        codes = [c for t, c in keys if t == same]
        assert codes == sorted(codes)
    assert items[0]["code"].startswith("B1")  # recently moved B1 before untouched B2


@pytest.mark.parametrize("params", [{"status": "LOST"}, {"level": "BOX"}])
def test_serials_invalid_enum_is_422(client, world, params) -> None:
    assert client.get("/serials", params=params).status_code == 422


def test_scan_events_filters(client, world) -> None:
    meta = world.scan_meta
    assert get(client, "/scan-events", serial_code="B2-P001-C001-U0002")["total"] == 25
    for result in ("ACCEPTED", "REJECTED", "SUSPICIOUS", "UNKNOWN"):
        want = sum(1 for m in meta if m[1] == result)
        assert get(client, "/scan-events", serial_code="B2-P001-C001-U0002", result=result)["total"] == want
    want = sum(1 for m in meta if m[2] == "CASHIER")
    assert get(client, "/scan-events", serial_code="B2-P001-C001-U0002", source="CASHIER")["total"] == want
    want = sum(1 for m in meta if m[3] == "SBY")
    assert get(client, "/scan-events", region_code="SBY")["total"] == want
    both = get(client, "/scan-events", serial_code="B2-P001-C001-U0002", result="REJECTED", source="CASHIER")
    assert all(i["result"] == "REJECTED" and i["source"] == "CASHIER" for i in both["items"])


def test_scan_events_time_window_and_order(client, world) -> None:
    lo, hi = NOW - timedelta(hours=1, minutes=10), NOW - timedelta(hours=1, minutes=5)
    body = get(client, "/scan-events", scanned_from=lo.isoformat(), scanned_to=hi.isoformat(), limit=100)
    want = sorted((m for m in world.scan_meta if lo <= m[4] <= hi), key=lambda m: (m[4], m[0]), reverse=True)
    assert ids(body) == [m[0] for m in want]
    assert body["total"] == 6
    stamps = [i["scanned_at"] for i in get(client, "/scan-events", limit=100)["items"]]
    assert stamps == sorted(stamps, reverse=True)


def test_scan_events_invalid_enum_is_422(client, world) -> None:
    assert client.get("/scan-events", params={"result": "MAYBE"}).status_code == 422
    assert client.get("/scan-events", params={"source": "ROBOT"}).status_code == 422


def test_scan_events_can_replace_anomalies_for_the_ui(client, world) -> None:
    ui = get(client, "/scan-events", result="SUSPICIOUS", limit=100)
    assert ui["total"] == sum(1 for m in world.scan_meta if m[1] == "SUSPICIOUS")


# --- traceability detail -------------------------------------------------

def test_serial_detail_for_pallet_carton_and_unit(client, world) -> None:
    pallet = get(client, "/serials/B1-P001")
    assert pallet["serial"]["level"] == "PALLET"
    assert pallet["ancestors"] == []
    assert ids({"items": pallet["children"]}, "code") == ["B1-P001-C001", "B1-P001-C002"]
    assert pallet["children_count"] == 2  # direct children only, not the 6 units below

    carton = get(client, "/serials/B1-P001-C001")
    assert [a["code"] for a in carton["ancestors"]] == ["B1-P001"]
    assert carton["children_count"] == 3

    unit = get(client, "/serials/B1-P001-C001-U0001")
    assert [a["code"] for a in unit["ancestors"]] == ["B1-P001", "B1-P001-C001"]  # root first
    assert (unit["children"], unit["children_count"]) == ([], 0)
    assert unit["serial"]["status"] == "SOLD"
    assert unit["distributor"] == {"id": world.d1, "name": "Dist JKT", "region_code": "JKT"}


def test_serial_detail_without_allocation_has_no_distributor(client, world) -> None:
    detail = get(client, "/serials/B2-P001")
    assert detail["distributor"] is None
    assert detail["recent_scans"] == []


def test_serial_detail_recent_scans_are_the_latest_20_newest_first(client, world) -> None:
    code = "B1-P001-C002-U0001"
    with SessionLocal() as db:
        for i in range(25):
            db.add(ScanEvent(serial_code=code, scanned_at=NOW - timedelta(minutes=i), source="CONSUMER", result="ACCEPTED", actor=f"x{i}"))
        db.commit()
    scans = get(client, f"/serials/{code}")["recent_scans"]
    assert len(scans) == 20
    assert [s["actor"] for s in scans] == [f"x{i}" for i in range(20)]  # x0 is the newest


def test_serial_detail_caps_children_but_reports_the_real_count(client, world, monkeypatch) -> None:
    monkeypatch.setattr(serial_service, "CHILDREN_LIMIT", 2)
    carton = get(client, "/serials/B1-P001-C001")
    assert len(carton["children"]) == 2
    assert carton["children_count"] == 3


def test_serial_detail_unknown_code_is_404(client, world) -> None:
    resp = client.get("/serials/NOPE")
    assert resp.status_code == 404
    assert resp.json()["error"] == "NOT_FOUND"


def test_existing_qr_route_is_not_shadowed_by_serial_detail(client, world) -> None:
    assert client.get("/serials/B1-P001/qr").json() == {"code": "B1-P001", "qr": sign("B1-P001")}


# --- POS and loyalty -----------------------------------------------------

def test_pos_transactions_filters_and_shape(client, world) -> None:
    def want(**cond):
        keep = [i for i, t in world.pos.items() if all(f(t) for f in cond.values())]
        return sorted(keep, key=lambda i: (world.pos[i]["occurred_at"], i), reverse=True)

    out1 = world.loc["out1"]
    body = get(client, "/pos/transactions", outlet_id=out1, limit=100)
    assert ids(body) == want(o=lambda t: t["outlet"] == out1)
    assert all(i["outlet_name"] == "Gerai Sudirman" for i in body["items"])

    flagged = get(client, "/pos/transactions", conflict_flag="true", limit=100)
    assert ids(flagged) == want(c=lambda t: t["conflict"])
    assert flagged["total"] == 5
    assert all(i["conflict_flag"] and i["conflict_note"] for i in flagged["items"])
    assert get(client, "/pos/transactions", conflict_flag="false")["total"] == 20

    both = get(client, "/pos/transactions", outlet_id=out1, conflict_flag="true", limit=100)
    assert ids(both) == want(o=lambda t: t["outlet"] == out1, c=lambda t: t["conflict"])


def test_pos_transactions_time_window(client, world) -> None:
    lo = NOW - timedelta(days=3) + timedelta(hours=2)
    hi = NOW - timedelta(days=3) + timedelta(hours=6)
    body = get(client, "/pos/transactions", occurred_from=lo.isoformat(), occurred_to=hi.isoformat(), limit=100)
    assert body["total"] == 5
    assert all(lo <= datetime.fromisoformat(i["occurred_at"]) <= hi for i in body["items"])


def test_loyalty_claims_filters(client, world) -> None:
    mine = get(client, "/loyalty/claims", account_id="acc-A", limit=100)
    # claimed_at falls as i grows and ids grow with i, so newest-first == ascending id here
    assert ids(mine) == sorted(i for i, c in world.claims.items() if c["account"] == "acc-A")
    assert mine["total"] == 4
    assert {i["account_id"] for i in mine["items"]} == {"acc-A"}
    one = get(client, "/loyalty/claims", serial_code="B1-P001-C001-U0001")
    assert one["total"] == 1 and one["items"][0]["points"] == 10
    assert get(client, "/loyalty/claims", account_id="nobody")["total"] == 0
    assert get(client, "/loyalty/claims")["total"] == 8


# --- guarantees that apply to every list endpoint ------------------------

LIST_URLS = [
    "/locations", "/distributors", "/skus", "/inventory", "/orders", "/batches", "/serials",
    "/serials/B1-P001", "/scan-events", "/pos/transactions", "/loyalty/claims",
]


def snapshot() -> dict:
    with SessionLocal() as db:
        models = [Batch, Distributor, Inventory, Location, LoyaltyClaim, Order, OrderItem, PosTransaction, ScanEvent, SerialUnit]
        counts = {m.__tablename__: db.scalar(select(func.count()).select_from(m)) for m in models}
        counts["_reserved"] = db.scalar(select(func.sum(Inventory.reserved)))
        counts["_updated"] = db.scalar(select(func.max(SerialUnit.updated_at)))
        return counts


def test_list_endpoints_have_no_side_effects(client, world) -> None:
    before = snapshot()
    for url in LIST_URLS:
        assert client.get(url).status_code == 200
    assert snapshot() == before


@pytest.mark.parametrize(
    "path,params,max_queries",
    [
        ("/orders", {"limit": 100}, 3),
        ("/inventory", {"limit": 100}, 3),
        ("/batches", {"limit": 100}, 4),
        ("/serials", {"limit": 100}, 3),
        ("/pos/transactions", {"limit": 100}, 3),
        ("/serials/B1-P001-C001-U0001", {}, 8),
    ],
)
def test_query_count_does_not_grow_with_page_size(client, world, path, params, max_queries) -> None:
    statements: list[str] = []

    def count(conn, cursor, statement, *args):
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", count)
    try:
        assert client.get(path, params=params).status_code == 200
    finally:
        event.remove(engine, "before_cursor_execute", count)
    # constant per request (count + page + a GROUP BY), never one query per row
    assert len(statements) <= max_queries, statements


def test_anomalies_keeps_its_original_list_contract(client, world) -> None:
    """The envelope is NOT applied here: demo.py and older tests index the body as a list (D-21)."""
    body = client.get("/anomalies").json()
    assert isinstance(body, list)


# --- determinism edge cases ----------------------------------------------

def test_rows_with_identical_timestamps_are_ordered_by_id_desc(client, world) -> None:
    """Ties on the sort timestamp must break on id, or pages can skip/repeat rows."""
    tie = NOW + timedelta(days=1)  # newer than everything in the fixture
    with SessionLocal() as db:
        orders = [Order(channel="D2C", status="CREATED", idempotency_key=f"tie-{n}", created_at=tie, expires_at=tie) for n in range(4)]
        events = [ScanEvent(serial_code="TIE", scanned_at=tie, source="CONSUMER", result="ACCEPTED") for _ in range(4)]
        txns = [
            PosTransaction(client_txn_id=f"tie-txn-{n:04d}", outlet_id=world.loc["out1"], items=[], occurred_at=tie)
            for n in range(4)
        ]
        db.add_all(orders + events + txns)
        db.commit()
        expected = {
            "/orders": sorted((o.id for o in orders), reverse=True),
            "/scan-events": sorted((e.id for e in events), reverse=True),
            "/pos/transactions": sorted((t.id for t in txns), reverse=True),
        }

    for path, want in expected.items():
        assert ids(get(client, path, limit=4)) == want, path
        # and walking one row at a time yields the same sequence
        walked = [ids(get(client, path, limit=1, offset=n))[0] for n in range(4)]
        assert walked == want, path


def test_naive_datetime_filter_is_read_as_utc_whatever_the_db_timezone(client, world) -> None:
    """A UI sending '2026-..T10:00:00' must mean UTC even if Postgres runs in another zone."""
    lo = NOW - timedelta(days=3) + timedelta(hours=5)
    aware = get(client, "/orders", created_from=lo.isoformat(), limit=100)

    def jakarta(dbapi_conn, _record) -> None:
        with dbapi_conn.cursor() as cur:
            cur.execute("SET TIME ZONE 'Asia/Jakarta'")

    engine.dispose()
    event.listen(engine, "connect", jakarta)
    try:
        naive = get(client, "/orders", created_from=lo.replace(tzinfo=None).isoformat(), limit=100)
    finally:
        event.remove(engine, "connect", jakarta)
        engine.dispose()
    assert ids(naive) == ids(aware)
    assert naive["total"] == aware["total"] == 20


@pytest.mark.parametrize(
    "path,order_by",
    [
        ("/orders", r"ORDER BY orders\.created_at DESC, orders\.id DESC"),
        ("/scan-events", r"ORDER BY scan_events\.scanned_at DESC, scan_events\.id DESC"),
        ("/pos/transactions", r"ORDER BY pos_transactions\.occurred_at DESC, pos_transactions\.id DESC"),
        ("/batches", r"ORDER BY batches\.produced_at DESC, batches\.id DESC"),
        ("/loyalty/claims", r"ORDER BY loyalty_claims\.claimed_at DESC, loyalty_claims\.id DESC"),
        ("/serials", r"ORDER BY serial_units\.updated_at DESC, serial_units\.code\b"),
        ("/inventory", r"ORDER BY inventory\.sku, inventory\.location_id, inventory\.id\b"),
    ],
)
def test_page_query_always_sorts_by_a_unique_tie_breaker(client, world, path, order_by) -> None:
    """Ties usually come back in a lucky order, so assert the guarantee in the SQL itself."""
    import re

    statements: list[str] = []

    def capture(conn, cursor, statement, *args):
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", capture)
    try:
        assert client.get(path).status_code == 200
    finally:
        event.remove(engine, "before_cursor_execute", capture)
    page_queries = [s for s in statements if "LIMIT" in s]
    assert page_queries, statements
    assert re.search(order_by, page_queries[-1]), page_queries[-1]
