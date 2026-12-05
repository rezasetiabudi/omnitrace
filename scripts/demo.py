"""4-scenario demo for the presentation.

Prerequisite: `docker compose up -d` (API at http://localhost:8000).
Run:       .venv/bin/python -m scripts.demo
The demo resets the `app` database (via seed) at the start so results are always the same.
"""

import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import httpx

from app.db import Base, SessionLocal, engine
from app.serial.signing import sign
from scripts.seed import BATCH_ID, SKU, seed

BASE_URL = os.getenv("OMNITRACE_URL", "http://localhost:8000")
api = httpx.Client(base_url=BASE_URL, timeout=30)

PALLET_JKT = f"{BATCH_ID}-P001"
PALLET_SBY = f"{BATCH_ID}-P002"


def unit(pallet: str, carton: int, n: int) -> str:
    return f"{pallet}-C{carton:03d}-U{n:04d}"


def title(text: str) -> None:
    print(f"\n{'=' * 70}\n{text}\n{'=' * 70}")


def step(text: str) -> None:
    print(f"\n> {text}")


def show(label: str, value) -> None:
    print(f"    {label:<34}{value}")


def scan(code: str, source: str, target: str, **extra) -> httpx.Response:
    return api.post("/scan", json={"qr": sign(code), "source": source, "target_status": target, **extra})


def verify(code: str, **params) -> dict:
    return api.get(f"/verify/{sign(code)}", params=params).json()


def reset_database() -> dict:
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        return seed(db)


# --- Scenario 1 -------------------------------------------------------------

def scenario_gray_market(ids: dict) -> None:
    title("SKENARIO 1: Gray-market, distributor Jakarta menjual ke Surabaya")
    dist_jkt, dist_sby = ids["distributors"]["jkt"], ids["distributors"]["sby"]

    step("Pallet 1 dikirim ke distributor Jakarta, pallet 2 ke Surabaya (1 scan per pallet, cascade ke 10 unit)")
    for pallet, dist in ((PALLET_JKT, dist_jkt), (PALLET_SBY, dist_sby)):
        scan(pallet, "WAREHOUSE", "IN_WAREHOUSE")
        scan(pallet, "DISTRIBUTOR", "DISTRIBUTED", distributor_id=dist)
    show("status unit Jakarta", verify(unit(PALLET_JKT, 1, 1), region_code="JKT")["reason"])

    step("Konsumen memindai 5 unit alokasi Jakarta: 2 di Jakarta, 3 di Surabaya (dijual diam-diam)")
    for n, region in enumerate(["JKT", "JKT", "SBY", "SBY", "SBY"], start=1):
        result = verify(unit(PALLET_JKT, 1, n), region_code=region)
        show(f"unit {n} dipindai di {region}", f"{result['verdict']}")
    show("alasan (unit 3)", verify(unit(PALLET_JKT, 1, 3), region_code="SBY")["reason"])

    step("Leakage report, bukti titik bocor tanpa inspeksi fisik")
    report = api.get(f"/distributors/{dist_jkt}/leakage-report").json()
    show("distributor", report["distributor"])
    show("unit sudah discan", report["scanned_units"])
    show("unit bocor ke wilayah lain", report["leaked_units"])
    show("LEAKAGE", f"{report['leakage_pct']}%")


# --- Scenario 2 -------------------------------------------------------------

def claim(code: str, account: str, **extra) -> httpx.Response:
    return api.post("/loyalty/claim", json={"qr": sign(code), "account_id": account, **extra})


def scenario_scan_fraud() -> None:
    title("SKENARIO 2: Fraud poin loyalty (scan di rak dan QR hasil foto)")
    shelf_unit, bought_unit, photo_unit = (unit(PALLET_SBY, 1, n) for n in (1, 2, 3))
    surabaya = {"lat": -7.2575, "lng": 112.7521}
    jakarta = {"lat": -6.2088, "lng": 106.8456}
    # Coordinates only, no region_code, so this scenario is not counted in
    # the leakage report (that is scenario 1's story).

    step("Oknum kasir memindai QR di rak untuk mengumpulkan poin, sebelum ada penjualan")
    resp = claim(shelf_unit, "cashier-evil")
    show("hasil klaim", f"{resp.status_code} {resp.json()['error']}")
    show("alasan", resp.json()["detail"])

    step("Pelanggan asli membeli unit (kasir menjualnya), lalu mengklaim poin")
    scan(bought_unit, "CASHIER", "SOLD")
    resp = claim(bought_unit, "customer-1")
    show("hasil klaim", f"{resp.status_code}, +{resp.json()['points']} poin")
    again = claim(bought_unit, "customer-1")
    show("pelanggan yang sama kirim ulang", f"{again.status_code} (poin tidak dibayar 2x)")
    thief = claim(bought_unit, "thief-9")
    show("orang lain dengan foto QR", f"{thief.status_code} {thief.json()['error']}")
    show("saldo customer-1", api.get("/loyalty/accounts/customer-1/points").json()["points"])
    show("saldo thief-9", api.get("/loyalty/accounts/thief-9/points").json()["points"])

    step("QR unit lain yang sudah terjual difoto lalu dipindai dari dua kota")
    scan(photo_unit, "CASHIER", "SOLD")
    show("scan asli di Surabaya", verify(photo_unit, **surabaya)["verdict"])
    held = claim(photo_unit, "customer-2", **jakarta)
    show("klaim dari Jakarta (detik kemudian)", f"{held.status_code} {held.json()['error']}")
    show("alasan", held.json()["detail"])

    step("QR yang sama dipindai berulang kali")
    verdicts = [verify(photo_unit, **jakarta)["verdict"] for _ in range(6)]
    show("urutan hasil", ", ".join(verdicts))

    step("Anomali terlihat di command center")
    for item in api.get("/anomalies").json()[:3]:
        show(item["serial_code"], item["reason"][:60])


# --- Scenario 3 -------------------------------------------------------------

def scenario_oversell(ids: dict) -> None:
    title("SKENARIO 3: 50 pembeli rebutan 10 unit (flash sale)")
    loc = ids["locations"]["gudang_flash"]
    before = api.get(f"/stock/{SKU}").json()
    show("stok Gudang Flash Sale sebelum", next(x for x in before["locations"] if x["location_id"] == loc))

    def buy(n: int) -> int:
        return api.post(
            "/orders", headers={"Idempotency-Key": f"flash-{uuid.uuid4()}"},
            json={"channel": "MARKETPLACE", "items": [{"sku": SKU, "location_id": loc, "qty": 1}]},
        ).status_code

    step("50 request serentak")
    with ThreadPoolExecutor(max_workers=50) as pool:
        codes = list(pool.map(buy, range(50)))
    after = next(x for x in api.get(f"/stock/{SKU}").json()["locations"] if x["location_id"] == loc)
    show("berhasil (201)", codes.count(201))
    show("ditolak stok habis (409)", codes.count(409))
    show("stok sesudah", after)

    step("Request yang sama dikirim ulang dengan Idempotency-Key sama (klien timeout lalu retry)")
    key = f"retry-{uuid.uuid4()}"
    other = ids["locations"]["gudang_pusat"]
    body = {"channel": "D2C", "items": [{"sku": SKU, "location_id": other, "qty": 2}]}
    first = api.post("/orders", headers={"Idempotency-Key": key}, json=body)
    second = api.post("/orders", headers={"Idempotency-Key": key}, json=body)
    show("request 1 / request 2", f"{first.status_code} / {second.status_code}")
    show("order id sama", first.json()["id"] == second.json()["id"])


# --- Scenario 4 -------------------------------------------------------------

def scenario_split_brain(ids: dict) -> None:
    title("SKENARIO 4: Split-brain, gerai offline menjual unit terakhir")
    outlet = ids["locations"]["gerai_kemang"]

    step("Server masih mengira stok Gerai Kemang = 1, order online masuk dan dibayar")
    order = api.post(
        "/orders", headers={"Idempotency-Key": f"web-{uuid.uuid4()}"},
        json={"channel": "D2C", "items": [{"sku": SKU, "location_id": outlet, "qty": 1}]},
    ).json()
    api.post(f"/orders/{order['id']}/pay")
    show("order online", f"#{order['id']} -> PAID (stok direservasi)")

    step("Internet gerai kembali, kasir sync transaksi offline yang SUDAH menjual unit itu")
    txn = {
        "client_txn_id": str(uuid.uuid4()),
        "occurred_at": datetime.now(timezone.utc).isoformat(),
        "items": [{"sku": SKU, "qty": 1}],
    }
    payload = {"outlet_id": outlet, "transactions": [txn]}
    result = api.post("/pos/sync", json=payload).json()["results"][0]
    show("hasil sync", result["status"])
    show("catatan", result["notes"][0])

    stock = next(x for x in api.get(f"/stock/{SKU}").json()["locations"] if x["location_id"] == outlet)
    show("stok sesudah (tidak negatif)", stock)
    show("status order online", api.get(f"/orders/{order['id']}").json()["status"])
    show("antrian kompensasi", [o["id"] for o in api.get("/admin/orders/needs-compensation").json()])

    step("Jaringan putus-nyambung: batch yang SAMA dikirim ulang")
    again = api.post("/pos/sync", json=payload).json()["results"][0]
    show("hasil kirim ulang", again["status"])
    after = next(x for x in api.get(f"/stock/{SKU}").json()["locations"] if x["location_id"] == outlet)
    show("on_hand tetap", after["on_hand"])


def command_center_summary() -> None:
    title("COMMAND CENTER: ringkasan akhir")
    data = api.get("/command-center/stock").json()
    for a in data["alerts"]:
        show(a["type"], a["message"])
    show("total stok", data["totals_by_sku"][SKU])
    anomalies = data["distribution_anomalies"]
    show("anomali terbaru", len(anomalies["recent"]))
    for leak in anomalies["leakage_by_distributor"]:
        show(f"leakage {leak['distributor']}", f"{leak['leakage_pct']}%")


def main() -> None:
    print(f"OmniTrace demo -> {BASE_URL}")
    ids = reset_database()
    scenario_gray_market(ids)
    scenario_scan_fraud()
    scenario_oversell(ids)
    scenario_split_brain(ids)
    command_center_summary()


if __name__ == "__main__":
    main()
