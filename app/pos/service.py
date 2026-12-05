"""Offline POS transaction sync.

Principle: a physical sale is a fact. Offline transactions are never rejected
because of stock. If system stock is short (an online order already took it),
the transaction is still recorded and flagged, and the losing online order is marked
NEEDS_COMPENSATION.
"""

from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.errors import NotFound
from app.query_utils import PageParams, as_utc, page_dict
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
    # One failed transaction does not fail the others in the batch.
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
        # Sorted by SKU so concurrent transactions lock rows in the same order.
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
        # Roll back this whole transaction: client_txn_id is undone too, so the
        # cashier can safely resend it later.
        db.rollback()
        return {"client_txn_id": txn.client_txn_id, "status": "FAILED", "error": str(exc)}

    if notes:
        return {"client_txn_id": txn.client_txn_id, "status": "CONFLICT", "notes": notes}
    return {"client_txn_id": txn.client_txn_id, "status": "APPLIED"}


def _as_utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def list_transactions_page(
    db: Session, page: PageParams, outlet_id, conflict_flag, occurred_from, occurred_to
) -> dict:
    rows, total = repo.search_transactions(
        db, page, outlet_id, conflict_flag, as_utc(occurred_from), as_utc(occurred_to)
    )
    return page_dict([dict(r._mapping) for r in rows], total, page)
