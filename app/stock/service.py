"""Stock & order business logic. Knows nothing about HTTP."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.errors import Conflict, InvalidTransition, NotFound, OrderExpired, OutOfStock
from app.models import Inventory, Order
from app.query_utils import PageParams, as_utc, page_dict
from app.stock import repository as repo

ORDER_TTL = timedelta(minutes=15)

# Allowed transitions table. Anything else is rejected.
ORDER_TRANSITIONS: dict[str, set[str]] = {
    "CREATED": {"PAID", "CANCELLED", "EXPIRED"},
    "PAID": {"ALLOCATED", "CANCELLED"},
    "ALLOCATED": {"FULFILLED", "CANCELLED"},
    # Lost to a POS sale; the reservation is already released. Resolved manually:
    # refund (CANCELLED). Re-allocation/backorder is deferred.
    "NEEDS_COMPENSATION": {"CANCELLED"},
    "FULFILLED": set(),
    "CANCELLED": set(),
    "EXPIRED": set(),
}
# Statuses that release the reservation when entered.
RELEASING = {"CANCELLED", "EXPIRED"}


@dataclass(frozen=True)
class ItemRequest:
    sku: str
    location_id: int
    qty: int


def available_to_promise(inv: Inventory) -> int:
    return inv.on_hand - inv.reserved - inv.quarantine


def get_stock(db: Session, sku: str) -> list[Inventory]:
    rows = repo.list_inventory(db, sku)
    if not rows:
        raise NotFound(f"SKU {sku} tidak ditemukan")
    return rows


def create_order(
    db: Session,
    idempotency_key: str,
    channel: str,
    items: list[ItemRequest],
) -> tuple[Order, bool]:
    """Return (order, created). created=False if the key was already used."""
    expires_at = datetime.now(timezone.utc) + ORDER_TTL
    try:
        order_id = repo.insert_order_if_new(
            db, idempotency_key, channel, expires_at
        )
        if order_id is None:
            db.rollback()
            existing = repo.get_order_by_key(db, idempotency_key)
            assert existing is not None
            return existing, False

        # Fixed (sku, location) order so two multi-item orders never wait on
        # each other in a circle (deadlock).
        for item in sorted(items, key=lambda i: (i.sku, i.location_id)):
            if not repo.try_reserve(db, item.sku, item.location_id, item.qty):
                raise OutOfStock(
                    f"Stok {item.sku} di lokasi {item.location_id} tidak cukup"
                )
            repo.add_order_item(
                db, order_id, item.sku, item.location_id, item.qty
            )
        db.commit()
    except Exception:
        # Rollback undoes the order + every earlier item reservation.
        db.rollback()
        raise
    return repo.get_order(db, order_id), True


def transition_order(db: Session, order_id: int, target: str) -> Order:
    try:
        # Lock the order row: two concurrent cancels take turns, the second one
        # sees CANCELLED and is rejected, so the reservation is not released twice.
        if target in RELEASING or target == "FULFILLED":
            # Lock order of resources: inventory rows first, then the order row.
            # record_physical_sale (POS sync) takes them in the same order. The
            # reverse used to deadlock a cashier sale against an order cancel.
            for sku, location_id in repo.order_item_keys(db, order_id):
                repo.lock_inventory(db, sku, location_id)
        order = repo.get_order(db, order_id, for_update=True)
        if order is None:
            raise NotFound(f"Order {order_id} tidak ditemukan")
        if target not in ORDER_TRANSITIONS[order.status]:
            raise InvalidTransition(f"{order.status} -> {target} tidak diizinkan")
        if (
            target == "PAID"
            and order.expires_at <= datetime.now(timezone.utc)
        ):
            raise OrderExpired("Order sudah melewati batas waktu bayar")

        if target in RELEASING and order.status != "NEEDS_COMPENSATION":
            # From NEEDS_COMPENSATION the reservation is already released; do not release twice.
            _release_items(db, order)
        elif target == "FULFILLED":
            _consume_items(db, order)
        order.status = target
        db.commit()
    except Exception:
        db.rollback()
        raise
    return order


def _release_items(db: Session, order: Order) -> None:
    for item in order.items:
        if not repo.release_reservation(
            db, item.sku, item.location_id, item.qty
        ):
            raise RuntimeError(f"Reservasi order {order.id} tidak konsisten")


def _consume_items(db: Session, order: Order) -> None:
    for item in order.items:
        if not repo.consume_reservation(
            db, item.sku, item.location_id, item.qty
        ):
            raise RuntimeError(f"Reservasi order {order.id} tidak konsisten")


def transition_order_and_reconcile(
    db: Session, order_id: int, target: str
) -> tuple[Order, list[int]]:
    """transition_order, then give freed stock to D2C orders that lost to a cashier.

    Returns (order, ids of orders restored). The restore runs AFTER the cancel is
    committed, in its own transaction, so a failure there can never undo the cancel.
    """
    keys = repo.order_item_keys(db, order_id) if target in RELEASING else []
    order = transition_order(db, order_id, target)
    restored = reconcile_waiting_orders(db, keys) if keys else []
    return order, restored


def reconcile_waiting_orders(db: Session, keys: list[tuple[str, int]]) -> list[int]:
    """Re-reserve D2C orders that lost to a cashier sale, oldest first.

    Only D2C is restored on its own. A lost marketplace order is usually already
    being refunded by an operator, so it is left alone. Whatever cannot be
    satisfied stays NEEDS_COMPENSATION (nothing is lost by waiting).
    """
    restored: list[int] = []
    for order_id in repo.waiting_d2c_order_ids(db, keys):
        if _restore_order(db, order_id):
            restored.append(order_id)
    return restored


def _restore_order(db: Session, order_id: int) -> bool:
    try:
        # Same lock order as everything else: inventory rows (sorted), then the order.
        for sku, location_id in repo.order_item_keys(db, order_id):
            repo.lock_inventory(db, sku, location_id)
        order = repo.get_order(db, order_id, for_update=True)
        if order is None or order.status != "NEEDS_COMPENSATION":
            db.rollback()  # someone else restored or refunded it first
            return False
        previous = order.status_before_compensation
        now = datetime.now(timezone.utc)
        if previous is None or (previous == "CREATED" and order.expires_at <= now):
            db.rollback()  # an unpaid order past its deadline stays dead
            return False
        for item in sorted(order.items, key=lambda i: (i.sku, i.location_id)):
            if not repo.try_reserve(db, item.sku, item.location_id, item.qty):
                db.rollback()  # all-or-nothing: earlier items are released too
                return False
        order.status = previous
        order.status_before_compensation = None
        order.note = "Dipulihkan otomatis setelah stok tersedia"
        db.commit()
        return True
    except Exception:
        db.rollback()
        raise


def expire_stale_orders(db: Session, now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    expired = 0
    for order_id in repo.find_stale_order_ids(db, now):
        try:
            transition_order_and_reconcile(db, order_id, "EXPIRED")
            expired += 1
        except InvalidTransition:
            # The order changed status between the SELECT and the lock (e.g. just paid).
            continue
    return expired


def quarantine(db: Session, sku: str, location_id: int, qty: int) -> None:
    if not repo.add_quarantine(db, sku, location_id, qty):
        db.rollback()
        raise OutOfStock("Stok available tidak cukup untuk dikarantina")
    db.commit()


def release_quarantine(
    db: Session, sku: str, location_id: int, qty: int
) -> None:
    if not repo.remove_quarantine(db, sku, location_id, qty):
        db.rollback()
        raise InvalidTransition("Jumlah karantina lebih kecil dari permintaan")
    db.commit()


def adjust_stock(
    db: Session, sku: str, location_id: int, counted: int, reason: str
) -> dict:
    """Set on_hand to a physically counted value (stock-take correction).

    The input is a target value, not a delta, so repeating the same request is
    harmless: the second call sees nothing to change and writes no audit row.
    """
    inv = repo.lock_inventory(db, sku, location_id)
    if inv is None:
        db.rollback()
        raise NotFound(f"{sku}: tidak ada stok terdaftar di lokasi {location_id}")
    previous = inv.on_hand
    held = inv.reserved + inv.quarantine
    if counted < held:
        db.rollback()
        # Lowering stock under what is already promised would break the CHECK
        # constraint; the reservations have to be cancelled or released first.
        raise Conflict(
            f"Hasil hitung {counted} lebih kecil dari stok yang sudah dipesan "
            f"({inv.reserved}) dan dikarantina ({inv.quarantine}). Batalkan order "
            f"atau lepas karantina dulu."
        )
    if counted != previous:
        repo.set_on_hand(db, inv, counted)
        repo.add_adjustment(db, sku, location_id, previous, counted, reason)
    db.commit()
    return {"sku": sku, "location_id": location_id, "previous_on_hand": previous, "on_hand": counted}


def set_online_buffer(
    db: Session, sku: str, location_id: int, buffer_qty: int
) -> dict:
    """Set how many units online orders must leave on the shelf (target value, so retries are harmless).

    Lowering the buffer frees stock, so lost D2C orders get another chance (D-25).
    """
    inv = repo.lock_inventory(db, sku, location_id)
    if inv is None:
        db.rollback()
        raise NotFound(f"{sku}: tidak ada stok terdaftar di lokasi {location_id}")
    previous = inv.online_buffer
    if buffer_qty != previous:
        repo.set_online_buffer(db, inv, buffer_qty)
    db.commit()
    restored = (
        reconcile_waiting_orders(db, [(sku, location_id)]) if buffer_qty < previous else []
    )
    return {
        "sku": sku, "location_id": location_id, "previous_buffer": previous,
        "online_buffer": buffer_qty, "restored_order_ids": restored,
    }


def record_physical_sale(
    db: Session, sku: str, location_id: int, qty: int, reason: str
) -> str | None:
    """Record physical goods that already left the shelf. Does NOT commit.

    Source order: free stock (ATP) first; if that is short, take from
    online reservations (unpaid ones are sacrificed first) and mark
    their orders NEEDS_COMPENSATION. Return a conflict note, or None if clean.
    """
    inv = repo.lock_inventory(db, sku, location_id)
    if inv is None:
        return f"{sku}: tidak ada stok terdaftar di outlet {location_id}"

    notes: list[str] = []
    if qty > inv.on_hand:
        notes.append(f"{sku}: stok sistem {inv.on_hand} < terjual {qty}")

    to_free = min(max(qty - available_to_promise(inv), 0), inv.reserved)
    if to_free > 0:
        freed, victims = 0, []
        for order in repo.find_reserving_orders(db, sku, location_id):
            if freed >= to_free:
                break
            freed += sum(
                i.qty for i in order.items
                if i.sku == sku and i.location_id == location_id
            )
            _release_items(db, order)
            order.status_before_compensation = order.status
            order.status = "NEEDS_COMPENSATION"
            order.note = reason
            victims.append(order.id)
        if freed < to_free:
            raise RuntimeError(f"Reservasi {sku} tidak cocok dengan order aktif")
        notes.append(f"{sku}: order online {victims} perlu kompensasi")

    repo.apply_physical_sale(db, sku, location_id, qty)
    return "; ".join(notes) or None


def orders_needing_compensation(db: Session) -> list[Order]:
    return repo.list_orders_by_status(db, "NEEDS_COMPENSATION")


def list_inventory_page(db, page: PageParams, sku, location_id, region_code, low_stock) -> dict:
    rows, total = repo.search_inventory(db, page, sku, location_id, region_code, low_stock)
    items = [
        {
            "id": r.id, "sku": r.sku,
            "location": {
                "id": r.location_id, "name": r.location_name,
                "type": r.location_type, "region_code": r.location_region_code,
            },
            "on_hand": r.on_hand, "reserved": r.reserved, "quarantine": r.quarantine,
            "available": r.available, "min_stock": r.min_stock,
            "online_buffer": r.online_buffer,
            "sellable_online": max(r.available - r.online_buffer, 0),
        }
        for r in rows
    ]
    return page_dict(items, total, page)


def list_orders_page(db, page: PageParams, status, channel, created_from, created_to, sku) -> dict:
    rows, total = repo.search_orders(
        db, page, status, channel, as_utc(created_from), as_utc(created_to), sku
    )
    return page_dict([dict(r._mapping) for r in rows], total, page)
