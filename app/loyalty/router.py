from datetime import datetime

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.db import get_db
from app.query_utils import PageParams
from app.schemas_common import Page, page_params
from app.loyalty import service
from app.loyalty.service import ClaimInput

router = APIRouter(tags=["loyalty"])


class ClaimIn(BaseModel):
    qr: str
    account_id: str = Field(min_length=1, max_length=100)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    region_code: str | None = None


@router.post("/loyalty/claim")
def claim(body: ClaimIn, response: Response, db: Session = Depends(get_db)) -> dict:
    result, created = service.claim_points(
        db, ClaimInput(body.qr, body.account_id, body.lat, body.lng, body.region_code)
    )
    response.status_code = 201 if created else 200
    return {
        "serial_code": result.serial_code,
        "account_id": result.account_id,
        "points": result.points,
        "already_claimed_by_you": not created,
    }


@router.get("/loyalty/accounts/{account_id}/points")
def points(account_id: str, db: Session = Depends(get_db)) -> dict:
    return service.account_points(db, account_id)


class ClaimItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    serial_code: str
    account_id: str
    points: int
    claimed_at: datetime


@router.get("/loyalty/claims", response_model=Page[ClaimItem])
def list_claims(
    account_id: str | None = None,
    serial_code: str | None = None,
    page: PageParams = Depends(page_params),
    db: Session = Depends(get_db),
) -> dict:
    return service.list_claims_page(db, page, account_id, serial_code)
