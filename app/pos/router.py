from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.orm import Session

from app.db import get_db
from app.pos import service
from app.pos.service import PosItem, PosTxn

router = APIRouter(tags=["pos"])


class PosItemIn(BaseModel):
    sku: str
    qty: int = Field(default=1, gt=0)
    serial_qr: str | None = None

    @model_validator(mode="after")
    def serial_means_single_unit(self) -> "PosItemIn":
        # Satu hologram = satu unit; beberapa unit = beberapa baris item.
        if self.serial_qr and self.qty != 1:
            raise ValueError("item dengan serial_qr harus qty = 1")
        return self


class PosTxnIn(BaseModel):
    client_txn_id: str = Field(min_length=8, max_length=64)  # UUID dari kasir
    occurred_at: datetime
    items: list[PosItemIn] = Field(min_length=1)


class SyncIn(BaseModel):
    outlet_id: int
    transactions: list[PosTxnIn] = Field(min_length=1, max_length=500)


@router.post("/pos/sync")
def sync(body: SyncIn, db: Session = Depends(get_db)) -> dict:
    txns = [
        PosTxn(
            t.client_txn_id,
            t.occurred_at,
            [PosItem(i.sku, i.qty, i.serial_qr) for i in t.items],
        )
        for t in body.transactions
    ]
    return {"results": service.sync_batch(db, body.outlet_id, txns)}
