from typing import Literal

from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db import get_db
from app.serial import anomaly, service
from app.serial.service import ScanInput

router = APIRouter(tags=["serial"])

Source = Literal["FACTORY", "WAREHOUSE", "DISTRIBUTOR", "CASHIER", "CONSUMER"]


class BatchIn(BaseModel):
    id: str
    sku: str
    mfg_location: str


class GenerateIn(BaseModel):
    pallets: int = Field(gt=0, le=100)
    cartons_per_pallet: int = Field(gt=0, le=100)
    units_per_carton: int = Field(gt=0, le=100)


class ScanIn(BaseModel):
    qr: str
    source: Source
    target_status: Literal["IN_WAREHOUSE", "DISTRIBUTED", "SOLD", "CLAIMED"]
    distributor_id: int | None = None
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    region_code: str | None = None
    actor: str | None = None
    scanned_at: datetime | None = None


@router.post("/batches", status_code=201)
def create_batch(body: BatchIn, db: Session = Depends(get_db)) -> dict:
    batch = service.create_batch(db, body.id, body.sku, body.mfg_location)
    return {"id": batch.id, "sku": batch.sku}


@router.post("/batches/{batch_id}/generate", status_code=201)
def generate(
    batch_id: str, body: GenerateIn, db: Session = Depends(get_db)
) -> dict:
    return service.generate_serials(
        db, batch_id, body.pallets, body.cartons_per_pallet, body.units_per_carton
    )


@router.get("/serials/{code}/qr")
def get_qr(code: str, db: Session = Depends(get_db)) -> dict:
    return {"code": code, "qr": service.qr_for(db, code)}


@router.post("/scan")
def scan(body: ScanIn, db: Session = Depends(get_db)) -> dict:
    unit = service.transition_serial(
        db,
        ScanInput(
            body.qr, body.source, body.lat, body.lng, body.region_code, body.actor,
            body.scanned_at,
        ),
        body.target_status,
        body.distributor_id,
    )
    return {"code": unit.code, "level": unit.level, "status": unit.status}


@router.get("/verify/{qr}")
def verify(
    qr: str,
    lat: float | None = None,
    lng: float | None = None,
    region_code: str | None = None,
    db: Session = Depends(get_db),
) -> dict:
    return service.verify_for_consumer(
        db, ScanInput(qr, "CONSUMER", lat, lng, region_code)
    )


@router.get("/anomalies")
def anomalies(db: Session = Depends(get_db)) -> list[dict]:
    return anomaly.list_anomalies(db)


@router.get("/distributors/{distributor_id}/leakage-report")
def leakage_report(distributor_id: int, db: Session = Depends(get_db)) -> dict:
    return anomaly.leakage_report(db, distributor_id)
