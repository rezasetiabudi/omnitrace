from typing import Literal

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.db import get_db
from app.enums import ScanResult, ScanSource, SerialLevel, SerialStatus
from app.query_utils import PageParams
from app.schemas_common import Page, page_params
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


class SerialBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    level: str
    status: str
    parent_code: str | None
    batch_id: str
    allocated_distributor_id: int | None
    updated_at: datetime


class DistributorBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    region_code: str


class ScanEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    serial_code: str
    scanned_at: datetime
    lat: float | None
    lng: float | None
    region_code: str | None
    source: str
    actor: str | None
    result: str
    reason: str | None


class BatchItem(BaseModel):
    id: str
    sku: str
    produced_at: datetime
    mfg_location: str
    serial_counts: dict[str, int]


class SerialDetail(BaseModel):
    serial: SerialBrief
    distributor: DistributorBrief | None
    ancestors: list[SerialBrief]  # root first, direct parent last
    children: list[SerialBrief]  # direct children only, capped (see children_count)
    children_count: int
    recent_scans: list[ScanEventOut]


@router.get("/batches", response_model=Page[BatchItem])
def list_batches(
    sku: str | None = None,
    page: PageParams = Depends(page_params),
    db: Session = Depends(get_db),
) -> dict:
    return service.list_batches_page(db, page, sku)


@router.get("/serials", response_model=Page[SerialBrief])
def list_serials(
    batch_id: str | None = None,
    status: SerialStatus | None = None,
    level: SerialLevel | None = None,
    parent_code: str | None = None,
    allocated_distributor_id: int | None = None,
    code_prefix: str | None = None,
    page: PageParams = Depends(page_params),
    db: Session = Depends(get_db),
) -> dict:
    return service.list_serials_page(
        db, page,
        batch_id=batch_id,
        status=status.value if status else None,
        level=level.value if level else None,
        parent_code=parent_code,
        allocated_distributor_id=allocated_distributor_id,
        code_prefix=code_prefix,
    )


@router.get("/serials/{code}", response_model=SerialDetail)
def serial_detail(code: str, db: Session = Depends(get_db)) -> dict:
    detail = service.get_serial_detail(db, code)
    return {"serial": detail.pop("unit"), **detail}


@router.get("/scan-events", response_model=Page[ScanEventOut])
def list_scan_events(
    serial_code: str | None = None,
    result: ScanResult | None = None,
    source: ScanSource | None = None,
    region_code: str | None = None,
    scanned_from: datetime | None = None,
    scanned_to: datetime | None = None,
    page: PageParams = Depends(page_params),
    db: Session = Depends(get_db),
) -> dict:
    return service.list_scan_events_page(
        db, page, scanned_from, scanned_to,
        serial_code=serial_code,
        result=result.value if result else None,
        source=source.value if source else None,
        region_code=region_code,
    )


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
    # Same bounds as POST /scan: a wild value would be stored as the last known
    # location and make the next honest scan look like impossible travel.
    lat: float | None = Query(default=None, ge=-90, le=90),
    lng: float | None = Query(default=None, ge=-180, le=180),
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
