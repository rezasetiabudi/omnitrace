from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.catalog import service
from app.db import get_db
from app.enums import LocationType

router = APIRouter(tags=["catalog"])


class LocationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    type: str
    region_code: str


class DistributorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    region_code: str


@router.get("/locations", response_model=list[LocationOut])
def locations(
    type: LocationType | None = None,
    region_code: str | None = None,
    db: Session = Depends(get_db),
):
    return service.locations(db, type.value if type else None, region_code)


@router.get("/distributors", response_model=list[DistributorOut])
def distributors(region_code: str | None = None, db: Session = Depends(get_db)):
    return service.distributors(db, region_code)


@router.get("/skus", response_model=list[str])
def skus(db: Session = Depends(get_db)) -> list[str]:
    return service.skus(db)
