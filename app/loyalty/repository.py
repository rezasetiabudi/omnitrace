from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import LoyaltyClaim
from app.query_utils import PageParams, paginate


def get_claim_by_serial(db: Session, serial_code: str) -> LoyaltyClaim | None:
    stmt = select(LoyaltyClaim).where(LoyaltyClaim.serial_code == serial_code)
    return db.scalars(stmt).first()


def count_claims_since(db: Session, account_id: str, since: datetime) -> int:
    stmt = select(func.count()).select_from(LoyaltyClaim).where(
        LoyaltyClaim.account_id == account_id, LoyaltyClaim.claimed_at >= since
    )
    return db.scalar(stmt) or 0


def insert_claim(db: Session, serial_code: str, account_id: str, points: int) -> int | None:
    """None = the serial was already claimed (UNIQUE backstop behind the row lock)."""
    stmt = (
        insert(LoyaltyClaim)
        .values(serial_code=serial_code, account_id=account_id, points=points)
        .on_conflict_do_nothing(index_elements=["serial_code"])
        .returning(LoyaltyClaim.id)
    )
    return db.execute(stmt).scalar_one_or_none()


def account_summary(db: Session, account_id: str) -> tuple[int, int]:
    stmt = select(
        func.coalesce(func.sum(LoyaltyClaim.points), 0), func.count()
    ).where(LoyaltyClaim.account_id == account_id)
    points, claims = db.execute(stmt).one()
    return int(points), int(claims)


def search_claims(db: Session, page: PageParams, account_id: str | None, serial_code: str | None):
    stmt = select(LoyaltyClaim)
    if account_id:
        stmt = stmt.where(LoyaltyClaim.account_id == account_id)
    if serial_code:
        stmt = stmt.where(LoyaltyClaim.serial_code == serial_code)
    stmt = stmt.order_by(LoyaltyClaim.claimed_at.desc(), LoyaltyClaim.id.desc())
    return paginate(db, stmt, page, scalars=True)
