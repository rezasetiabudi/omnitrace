from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app import models  # noqa: F401  (registers tables on Base.metadata)
from app.catalog.router import router as catalog_router
from app.command_center.router import router as command_center_router
from app.config import CORS_ORIGINS
from app.db import Base, engine, get_db
from app.errors import DomainError
from app.loyalty.router import router as loyalty_router
from app.pos.router import router as pos_router
from app.serial.router import router as serial_router
from app.stock.router import router as stock_router


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    # create_all instead of Alembic: prototype, schema is always built from scratch.
    Base.metadata.create_all(engine)
    yield


app = FastAPI(
    title="OmniTrace",
    description="Satu kode, satu unit, dari pabrik sampai konsumen.",
    lifespan=lifespan,
)


app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "Idempotency-Key"],
)

app.include_router(stock_router)
app.include_router(catalog_router)
app.include_router(serial_router)
app.include_router(pos_router)
app.include_router(command_center_router)
app.include_router(loyalty_router)


@app.exception_handler(DomainError)
def domain_error_handler(_: Request, exc: DomainError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": exc.code, "detail": str(exc)},
    )


@app.get("/health")
def health(db: Session = Depends(get_db)) -> dict[str, str]:
    db.execute(text("SELECT 1"))
    return {"status": "ok", "database": "ok"}
