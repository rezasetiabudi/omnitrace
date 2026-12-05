from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db import get_db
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
