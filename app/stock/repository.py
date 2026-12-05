"""Akses data stok & order. Semua perubahan stok = satu UPDATE atomic.

Pola: UPDATE ... WHERE <syarat cukup>. Di Postgres, dua UPDATE ke baris yang
sama dieksekusi bergiliran (row lock), dan yang kedua mengevaluasi ulang
WHERE terhadap nilai terbaru. Jadi syarat "stok cukup" dicek dan diubah
dalam satu langkah, tidak ada celah di antara baca dan tulis.
"""

from datetime import datetime

from sqlalchemy import case, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import Inventory, Order, OrderItem

AVAILABLE = Inventory.on_hand - Inventory.reserved - Inventory.quarantine
NO_SYNC = {"synchronize_session": False}


def _update_inventory(
    db: Session, sku: str, location_id: int, condition, **values
) -> bool:
    stmt = (
        update(Inventory)
        .where(
            Inventory.sku == sku,
            Inventory.location_id == location_id,
            condition,
        )
        .values(**values)
        .execution_options(**NO_SYNC)
    )
    return db.execute(stmt).rowcount == 1


def list_inventory(db: Session, sku: str) -> list[Inventory]:
    stmt = (
        select(Inventory)
        .where(Inventory.sku == sku)
        .order_by(Inventory.location_id)
    )
    return list(db.scalars(stmt))


def try_reserve(db: Session, sku: str, location_id: int, qty: int) -> bool:
    return _update_inventory(
        db, sku, location_id, AVAILABLE >= qty,
        reserved=Inventory.reserved + qty,
    )


def release_reservation(
    db: Session, sku: str, location_id: int, qty: int
) -> bool:
    return _update_inventory(
        db, sku, location_id, Inventory.reserved >= qty,
        reserved=Inventory.reserved - qty,
    )


def consume_reservation(
    db: Session, sku: str, location_id: int, qty: int
) -> bool:
    # Barang keluar gudang: stok fisik dan reservasi turun bersamaan.
    return _update_inventory(
        db, sku, location_id, Inventory.reserved >= qty,
        on_hand=Inventory.on_hand - qty,
        reserved=Inventory.reserved - qty,
    )


def add_quarantine(db: Session, sku: str, location_id: int, qty: int) -> bool:
    # Hanya stok yang masih available (ATP) yang boleh dikarantina;
    # stok yang sudah dipesan tidak ditarik diam-diam dari pembeli.
    return _update_inventory(
        db, sku, location_id, AVAILABLE >= qty,
        quarantine=Inventory.quarantine + qty,
    )


def remove_quarantine(
    db: Session, sku: str, location_id: int, qty: int
) -> bool:
    return _update_inventory(
        db, sku, location_id, Inventory.quarantine >= qty,
        quarantine=Inventory.quarantine - qty,
    )


def insert_order_if_new(
    db: Session, idempotency_key: str, channel: str, expires_at: datetime
) -> int | None:
    """Return id order baru, atau None kalau key sudah pernah dipakai.

    ON CONFLICT DO NOTHING: request kedua dengan key sama menunggu
    transaksi pertama selesai (unique index), lalu tidak menyisipkan apa-apa.
    """
    stmt = (
        insert(Order)
        .values(
            idempotency_key=idempotency_key,
            channel=channel,
            status="CREATED",
            expires_at=expires_at,
        )
        .on_conflict_do_nothing(index_elements=["idempotency_key"])
        .returning(Order.id)
    )
    return db.execute(stmt).scalar_one_or_none()


def add_order_item(
    db: Session, order_id: int, sku: str, location_id: int, qty: int
) -> None:
    db.add(
        OrderItem(
            order_id=order_id, sku=sku, location_id=location_id, qty=qty
        )
    )


def get_order(
    db: Session, order_id: int, for_update: bool = False
) -> Order | None:
    stmt = select(Order).where(Order.id == order_id)
    if for_update:
        stmt = stmt.with_for_update()
    return db.scalars(stmt).first()


def get_order_by_key(db: Session, idempotency_key: str) -> Order | None:
    stmt = select(Order).where(Order.idempotency_key == idempotency_key)
    return db.scalars(stmt).first()


def find_stale_order_ids(db: Session, now: datetime) -> list[int]:
    stmt = select(Order.id).where(
        Order.status == "CREATED", Order.expires_at <= now
    )
    return list(db.scalars(stmt))


def lock_inventory(db: Session, sku: str, location_id: int) -> Inventory | None:
    stmt = (
        select(Inventory)
        .where(Inventory.sku == sku, Inventory.location_id == location_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return db.scalars(stmt).first()


def apply_physical_sale(db: Session, sku: str, location_id: int, qty: int) -> None:
    """Kurangi stok fisik. Kasir adalah fakta: tidak pernah ditolak karena stok.

    on_hand dijepit di 0 (CHECK melarang negatif), karantina dijepit supaya
    reserved + quarantine <= on_hand tetap terpenuhi. Reservasi yang tersisa
    sudah dilepas lebih dulu oleh pemanggil (lihat service.record_physical_sale).
    """
    result = db.execute(
        text(
            """
            UPDATE inventory
            SET on_hand = GREATEST(on_hand - :qty, 0),
                quarantine = LEAST(quarantine, GREATEST(on_hand - :qty, 0) - reserved)
            WHERE sku = :sku AND location_id = :loc
              AND reserved <= GREATEST(on_hand - :qty, 0)
            """
        ),
        {"qty": qty, "sku": sku, "loc": location_id},
    )
    if result.rowcount != 1:
        raise RuntimeError("Stok tidak konsisten setelah pelepasan reservasi")


# Order yang belum dibayar dikorbankan lebih dulu, lalu yang sudah dibayar.
_VICTIM_PRIORITY = case(
    (Order.status == "CREATED", 0),
    (Order.status == "PAID", 1),
    else_=2,
)


def find_reserving_orders(db: Session, sku: str, location_id: int) -> list[Order]:
    stmt = (
        select(Order)
        .join(OrderItem, OrderItem.order_id == Order.id)
        .where(
            OrderItem.sku == sku,
            OrderItem.location_id == location_id,
            Order.status.in_(("CREATED", "PAID", "ALLOCATED")),
        )
        .order_by(_VICTIM_PRIORITY, Order.created_at.desc(), Order.id.desc())
        .with_for_update(of=Order)
    )
    return list(db.scalars(stmt).unique())


def list_orders_by_status(db: Session, status: str) -> list[Order]:
    return list(db.scalars(select(Order).where(Order.status == status).order_by(Order.id)))
