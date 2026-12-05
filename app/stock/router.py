from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Header, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db import get_db
from app.enums import OrderChannel, OrderStatus
from app.errors import NotFound
from app.query_utils import PageParams
from app.schemas_common import Page, page_params
from app.stock import repository, service
from app.stock.service import ItemRequest

router = APIRouter(tags=["stock"])


class ItemIn(BaseModel):
    sku: str
    location_id: int
    qty: int = Field(gt=0)


class OrderIn(BaseModel):
    channel: Literal["D2C", "MARKETPLACE", "POS"]
    items: list[ItemIn] = Field(min_length=1)


class OrderItemOut(BaseModel):
    sku: str
    location_id: int
    qty: int


class OrderOut(BaseModel):
    id: int
    channel: str
    status: str
    expires_at: str
    items: list[OrderItemOut]
    # Only filled by cancel/expire: D2C orders given back their stock automatically.
    restored_order_ids: list[int] = []


class LocationBrief(BaseModel):
    id: int
    name: str
    type: str
    region_code: str


class InventoryItem(BaseModel):
    id: int
    sku: str
    location: LocationBrief
    on_hand: int
    reserved: int
    quarantine: int
    available: int
    min_stock: int
    online_buffer: int
    sellable_online: int


class OrderListItem(BaseModel):
    id: int
    channel: str
    status: str
    created_at: datetime
    expires_at: datetime
    note: str | None
    item_count: int
    total_qty: int


class QuarantineIn(BaseModel):
    sku: str
    location_id: int
    qty: int = Field(gt=0)


def _order_out(order) -> OrderOut:
    return OrderOut(
        id=order.id,
        channel=order.channel,
        status=order.status,
        expires_at=order.expires_at.isoformat(),
        items=[
            OrderItemOut(sku=i.sku, location_id=i.location_id, qty=i.qty)
            for i in order.items
        ],
    )


@router.get("/stock/{sku}")
def get_stock(sku: str, db: Session = Depends(get_db)) -> dict:
    rows = service.get_stock(db, sku)
    return {
        "sku": sku,
        "atp_total": sum(service.available_to_promise(r) for r in rows),
        "locations": [
            {
                "location_id": r.location_id,
                "on_hand": r.on_hand,
                "reserved": r.reserved,
                "quarantine": r.quarantine,
                "atp": service.available_to_promise(r),
            }
            for r in rows
        ],
    }


@router.get("/inventory", response_model=Page[InventoryItem])
def list_inventory(
    sku: str | None = None,
    location_id: int | None = None,
    region_code: str | None = None,
    low_stock: bool | None = None,
    page: PageParams = Depends(page_params),
    db: Session = Depends(get_db),
) -> dict:
    return service.list_inventory_page(db, page, sku, location_id, region_code, low_stock)


@router.get("/orders", response_model=Page[OrderListItem])
def list_orders(
    status: OrderStatus | None = None,
    channel: OrderChannel | None = None,
    created_from: datetime | None = None,
    created_to: datetime | None = None,
    sku: str | None = None,
    page: PageParams = Depends(page_params),
    db: Session = Depends(get_db),
) -> dict:
    return service.list_orders_page(
        db, page,
        status.value if status else None,
        channel.value if channel else None,
        created_from, created_to, sku,
    )


@router.post("/orders", response_model=OrderOut)
def create_order(
    body: OrderIn,
    response: Response,
    idempotency_key: str = Header(min_length=1, max_length=100),
    db: Session = Depends(get_db),
) -> OrderOut:
    items = [ItemRequest(i.sku, i.location_id, i.qty) for i in body.items]
    order, created = service.create_order(
        db, idempotency_key, body.channel, items
    )
    response.status_code = 201 if created else 200
    return _order_out(order)


@router.get("/orders/{order_id}", response_model=OrderOut)
def get_order(order_id: int, db: Session = Depends(get_db)) -> OrderOut:
    order = repository.get_order(db, order_id)
    if order is None:
        raise NotFound(f"Order {order_id} tidak ditemukan")
    return _order_out(order)


@router.post("/orders/{order_id}/{action}", response_model=OrderOut)
def order_action(
    order_id: int,
    action: Literal["pay", "allocate", "fulfill", "cancel"],
    db: Session = Depends(get_db),
) -> OrderOut:
    target = {
        "pay": "PAID",
        "allocate": "ALLOCATED",
        "fulfill": "FULFILLED",
        "cancel": "CANCELLED",
    }[action]
    order, restored = service.transition_order_and_reconcile(db, order_id, target)
    out = _order_out(order)
    out.restored_order_ids = restored
    return out


@router.get("/admin/orders/needs-compensation", response_model=list[OrderOut])
def needs_compensation(db: Session = Depends(get_db)) -> list[OrderOut]:
    return [_order_out(o) for o in service.orders_needing_compensation(db)]


@router.post("/admin/expire-stale-orders")
def expire_stale_orders(db: Session = Depends(get_db)) -> dict[str, int]:
    return {"expired": service.expire_stale_orders(db)}


class AdjustStockIn(BaseModel):
    sku: str
    location_id: int
    counted_qty: int = Field(ge=0)
    reason: str = Field(min_length=3, max_length=500)


@router.post("/admin/inventory/adjust")
def adjust_stock(body: AdjustStockIn, db: Session = Depends(get_db)) -> dict:
    return service.adjust_stock(db, body.sku, body.location_id, body.counted_qty, body.reason.strip())


class OnlineBufferIn(BaseModel):
    sku: str
    location_id: int
    buffer_qty: int = Field(ge=0)


@router.post("/admin/inventory/online-buffer")
def set_online_buffer(body: OnlineBufferIn, db: Session = Depends(get_db)) -> dict:
    return service.set_online_buffer(db, body.sku, body.location_id, body.buffer_qty)


@router.post("/admin/quarantine")
def quarantine(body: QuarantineIn, db: Session = Depends(get_db)) -> dict:
    service.quarantine(db, body.sku, body.location_id, body.qty)
    return {"status": "ok"}


@router.post("/admin/release-quarantine")
def release_quarantine(
    body: QuarantineIn, db: Session = Depends(get_db)
) -> dict:
    service.release_quarantine(db, body.sku, body.location_id, body.qty)
    return {"status": "ok"}
