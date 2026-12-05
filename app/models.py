from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def enum_check(column: str, values: tuple[str, ...]) -> CheckConstraint:
    # String + CHECK instead of a Postgres ENUM: without Alembic, ALTER TYPE is painful;
    # a CHECK is easy to change and still rejects bad values at the DB level.
    allowed = ", ".join(f"'{v}'" for v in values)
    return CheckConstraint(f"{column} IN ({allowed})", name=f"ck_{column}")


SERIAL_LEVELS = ("UNIT", "CARTON", "PALLET")
SERIAL_STATUSES = ("PRODUCED", "IN_WAREHOUSE", "DISTRIBUTED", "SOLD", "CLAIMED")
SCAN_SOURCES = ("FACTORY", "WAREHOUSE", "DISTRIBUTOR", "CASHIER", "CONSUMER")
SCAN_RESULTS = ("ACCEPTED", "REJECTED", "SUSPICIOUS", "UNKNOWN")
HELD_CLAIM_STATUSES = ("PENDING", "APPROVED", "REJECTED")
LOCATION_TYPES = ("WAREHOUSE", "HUB", "OUTLET")
ORDER_CHANNELS = ("D2C", "MARKETPLACE", "POS")
ORDER_STATUSES = (
    "CREATED",
    "PAID",
    "ALLOCATED",
    "FULFILLED",
    "CANCELLED",
    "EXPIRED",
    "NEEDS_COMPENSATION",
)


class Batch(Base):
    __tablename__ = "batches"
    __table_args__ = (Index("ix_batches_sku", "sku"),)

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    sku: Mapped[str] = mapped_column(String(40))
    produced_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )
    mfg_location: Mapped[str] = mapped_column(String(100))


class Distributor(Base):
    __tablename__ = "distributors"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    region_code: Mapped[str] = mapped_column(String(20))


class Location(Base):
    __tablename__ = "locations"
    __table_args__ = (enum_check("type", LOCATION_TYPES),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    type: Mapped[str] = mapped_column(String(20))
    region_code: Mapped[str] = mapped_column(String(20))


class SerialUnit(Base):
    __tablename__ = "serial_units"
    __table_args__ = (
        enum_check("level", SERIAL_LEVELS),
        enum_check("status", SERIAL_STATUSES),
        Index("ix_serial_batch_status", "batch_id", "status"),
        Index("ix_serial_distributor", "allocated_distributor_id"),
        Index("ix_serial_updated", "updated_at", "code"),
    )

    code: Mapped[str] = mapped_column(String(64), primary_key=True)
    level: Mapped[str] = mapped_column(String(10))
    parent_code: Mapped[str | None] = mapped_column(
        ForeignKey("serial_units.code"), index=True
    )
    batch_id: Mapped[str] = mapped_column(ForeignKey("batches.id"))
    status: Mapped[str] = mapped_column(String(20), default="PRODUCED")
    allocated_distributor_id: Mapped[int | None] = mapped_column(
        ForeignKey("distributors.id")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class ScanEvent(Base):
    __tablename__ = "scan_events"
    __table_args__ = (
        enum_check("source", SCAN_SOURCES),
        enum_check("result", SCAN_RESULTS),
        Index("ix_scan_serial_time", "serial_code", "scanned_at"),
        Index("ix_scan_result_time", "result", "scanned_at"),
        Index("ix_scan_time", "scanned_at", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    # Intentionally no FK: a scan of a fake serial (absent from serial_units)
    # is itself counterfeit evidence and must still be recorded.
    serial_code: Mapped[str] = mapped_column(String(64))
    scanned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )
    lat: Mapped[float | None] = mapped_column(Float)
    lng: Mapped[float | None] = mapped_column(Float)
    region_code: Mapped[str | None] = mapped_column(String(20))
    source: Mapped[str] = mapped_column(String(20))
    actor: Mapped[str | None] = mapped_column(String(100))
    result: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str | None] = mapped_column(String(200))


class Inventory(Base):
    __tablename__ = "inventory"
    __table_args__ = (
        UniqueConstraint("sku", "location_id", name="uq_inventory_sku_loc"),
        Index("ix_inventory_location", "location_id"),
        CheckConstraint(
            "on_hand >= 0 AND reserved >= 0 AND quarantine >= 0",
            name="ck_inventory_non_negative",
        ),
        CheckConstraint(
            "reserved + quarantine <= on_hand",
            name="ck_inventory_not_overcommitted",
        ),
        CheckConstraint("online_buffer >= 0", name="ck_inventory_buffer_non_negative"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sku: Mapped[str] = mapped_column(String(40))
    location_id: Mapped[int] = mapped_column(ForeignKey("locations.id"))
    on_hand: Mapped[int] = mapped_column(Integer, default=0)
    reserved: Mapped[int] = mapped_column(Integer, default=0)
    quarantine: Mapped[int] = mapped_column(Integer, default=0)
    min_stock: Mapped[int] = mapped_column(Integer, default=0)
    # Units online orders may NOT take: kept on the shelf for walk-in customers,
    # so an offline cashier selling the last unit is less likely to collide with
    # an online order. Cashier sales ignore it.
    online_buffer: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        enum_check("channel", ORDER_CHANNELS),
        enum_check("status", ORDER_STATUSES),
        Index("ix_orders_status_created", "status", "created_at"),
        Index("ix_orders_created", "created_at", "id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    channel: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default="CREATED")
    idempotency_key: Mapped[str] = mapped_column(String(100), unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    note: Mapped[str | None] = mapped_column(String(200))
    # Status the order had when a cashier sale took its stock. Needed to put it
    # back exactly where it was (a paid order must not become unpaid again).
    status_before_compensation: Mapped[str | None] = mapped_column(String(20))
    items: Mapped[list["OrderItem"]] = relationship(
        lazy="selectin", order_by="OrderItem.id"
    )


class OrderItem(Base):
    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint("qty > 0", name="ck_order_item_qty"),
        Index("ix_order_items_sku", "sku"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id"), index=True
    )
    sku: Mapped[str] = mapped_column(String(40))
    location_id: Mapped[int] = mapped_column(ForeignKey("locations.id"))
    qty: Mapped[int] = mapped_column(Integer)


class PosTransaction(Base):
    __tablename__ = "pos_transactions"
    __table_args__ = (
        Index("ix_pos_outlet_occurred", "outlet_id", "occurred_at"),
        Index("ix_pos_occurred", "occurred_at", "id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # UNIQUE = sync idempotency key: resending a batch never duplicates.
    client_txn_id: Mapped[str] = mapped_column(String(64), unique=True)
    outlet_id: Mapped[int] = mapped_column(ForeignKey("locations.id"))
    items: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    synced_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )
    conflict_flag: Mapped[bool] = mapped_column(Boolean, default=False)
    conflict_note: Mapped[str | None] = mapped_column(String(500))
    # A conflict stays flagged forever (it is history); review is tracked
    # separately so the "needs review" queue can empty out.
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolution_note: Mapped[str | None] = mapped_column(String(500))


class LoyaltyClaim(Base):
    __tablename__ = "loyalty_claims"
    __table_args__ = (CheckConstraint("points > 0", name="ck_loyalty_points_positive"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # UNIQUE = a serial can only be claimed once, even with 2 concurrent requests.
    serial_code: Mapped[str] = mapped_column(
        ForeignKey("serial_units.code"), unique=True
    )
    account_id: Mapped[str] = mapped_column(String(100), index=True)
    points: Mapped[int] = mapped_column(Integer)
    claimed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )


class HeldClaim(Base):
    """A loyalty claim held for human review instead of paying out immediately."""

    __tablename__ = "held_claims"
    __table_args__ = (
        # One row per (serial, account): the same account retrying does not pile up reviews.
        UniqueConstraint("serial_code", "account_id", name="uq_held_serial_account"),
        enum_check("status", HELD_CLAIM_STATUSES),
        Index("ix_held_status_time", "status", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    serial_code: Mapped[str] = mapped_column(ForeignKey("serial_units.code"))
    account_id: Mapped[str] = mapped_column(String(100))
    reason: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(20), default="PENDING")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolution_note: Mapped[str | None] = mapped_column(String(500))


class StockAdjustment(Base):
    """Audit trail for manual stock-count corrections (who/why/before/after)."""

    __tablename__ = "stock_adjustments"
    __table_args__ = (
        Index("ix_stock_adj_sku_loc", "sku", "location_id"),
        CheckConstraint(
            "previous_on_hand >= 0 AND new_on_hand >= 0",
            name="ck_stock_adjustment_non_negative",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sku: Mapped[str] = mapped_column(String(64))
    location_id: Mapped[int] = mapped_column(ForeignKey("locations.id"))
    previous_on_hand: Mapped[int] = mapped_column(Integer)
    new_on_hand: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
