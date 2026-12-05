from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.command_center import service
from app.db import get_db

router = APIRouter(tags=["command-center"])


@router.get("/command-center/stock")
def stock(db: Session = Depends(get_db)) -> dict:
    return service.stock_overview(db)
