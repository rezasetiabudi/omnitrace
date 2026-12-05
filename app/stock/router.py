from typing import Literal

from fastapi import APIRouter, Depends, Header, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import NotFound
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
    return _order_out(service.transition_order(db, order_id, target))


@router.get("/admin/orders/needs-compensation", response_model=list[OrderOut])
def needs_compensation(db: Session = Depends(get_db)) -> list[OrderOut]:
    return [_order_out(o) for o in service.orders_needing_compensation(db)]


@router.post("/admin/expire-stale-orders")
def expire_stale_orders(db: Session = Depends(get_db)) -> dict[str, int]:
    return {"expired": service.expire_stale_orders(db)}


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
