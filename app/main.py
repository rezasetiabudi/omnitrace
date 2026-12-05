from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from sqlalchemy import text
from sqlalchemy.orm import Session

from app import models  # noqa: F401  (registrasi tabel ke Base.metadata)
from app.db import Base, engine, get_db


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    # create_all, bukan Alembic: prototipe, skema dibangun dari nol.
    Base.metadata.create_all(engine)
    yield


app = FastAPI(
    title="OmniTrace",
    description="Satu kode, satu unit, dari pabrik sampai konsumen.",
    lifespan=lifespan,
)


@app.get("/health")
def health(db: Session = Depends(get_db)) -> dict[str, str]:
    db.execute(text("SELECT 1"))
    return {"status": "ok", "database": "ok"}
