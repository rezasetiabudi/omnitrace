"""Sinkronisasi transaksi POS offline.

Prinsip: penjualan fisik adalah fakta. Transaksi offline tidak pernah ditolak
karena stok. Kalau stok sistem kurang (order online sudah mengambilnya),
transaksi tetap dicatat, di-flag, dan order online yang kalah ditandai
NEEDS_COMPENSATION.
"""

from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.errors import NotFound
from app.pos import repository as repo
from app.serial import service as serial_service
from app.serial.service import ScanInput
from app.stock import service as stock_service


@dataclass(frozen=True)
class PosItem:
    sku: str
    qty: int = 1
    serial_qr: str | None = None


@dataclass(frozen=True)
class PosTxn:
    client_txn_id: str
    occurred_at: datetime
    items: list[PosItem]


def sync_batch(db: Session, outlet_id: int, txns: list[PosTxn]) -> list[dict]:
    outlet = repo.get_outlet(db, outlet_id)
    if outlet is None:
        raise NotFound(f"Outlet {outlet_id} tidak ditemukan")
    # Satu transaksi gagal tidak menggagalkan yang lain di batch.
    return [_process(db, outlet, txn) for txn in txns]


def _process(db: Session, outlet, txn: PosTxn) -> dict:
    occurred_at = _as_utc(txn.occurred_at)
    try:
        txn_id = repo.insert_txn_if_new(
            db,
            txn.client_txn_id,
            outlet.id,
            [{"sku": i.sku, "qty": i.qty, "serial_qr": i.serial_qr} for i in txn.items],
            occurred_at,
        )
        if txn_id is None:
            db.rollback()
            return {"client_txn_id": txn.client_txn_id, "status": "DUPLICATE"}

        notes: list[str] = []
        reason = f"Dikalahkan penjualan POS {txn.client_txn_id}"
        # Urut per SKU supaya dua transaksi serentak mengunci baris dengan urutan sama.
        for item in sorted(txn.items, key=lambda i: i.sku):
            note = stock_service.record_physical_sale(
                db, item.sku, outlet.id, item.qty, reason
            )
            if note:
                notes.append(note)
            if item.serial_qr:
                scan = ScanInput(
                    item.serial_qr, "CASHIER",
                    region_code=outlet.region_code,
                    actor=f"outlet:{outlet.id}",
                    scanned_at=occurred_at,
                )
                problem = serial_service.sell_in_pos(db, scan)
                if problem:
                    notes.append(problem)

        if notes:
            repo.mark_conflict(db, txn_id, " | ".join(notes))
        db.commit()
    except Exception as exc:
        # Rollback seluruh transaksi ini: client_txn_id ikut batal, jadi kasir
        # aman mengirim ulang nanti.
        db.rollback()
        return {"client_txn_id": txn.client_txn_id, "status": "FAILED", "error": str(exc)}

    if notes:
        return {"client_txn_id": txn.client_txn_id, "status": "CONFLICT", "notes": notes}
    return {"client_txn_id": txn.client_txn_id, "status": "APPLIED"}


def _as_utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
