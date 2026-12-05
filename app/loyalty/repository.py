from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import HeldClaim, LoyaltyClaim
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


def add_held_claim(db: Session, serial_code: str, account_id: str, reason: str) -> None:
    stmt = (
        insert(HeldClaim)
        .values(serial_code=serial_code, account_id=account_id, reason=reason[:500])
        .on_conflict_do_nothing(constraint="uq_held_serial_account")
    )
    db.execute(stmt)


def get_held_claim(db: Session, held_id: int, for_update: bool = False) -> HeldClaim | None:
    stmt = select(HeldClaim).where(HeldClaim.id == held_id)
    if for_update:
        # populate_existing: the row was already loaded unlocked, and a plain locked
        # re-select would return the stale cached status instead of the committed one.
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    return db.scalars(stmt).first()


def search_held_claims(db: Session, page: PageParams, status: str | None):
    stmt = select(HeldClaim)
    if status:
        stmt = stmt.where(HeldClaim.status == status)
    stmt = stmt.order_by(HeldClaim.created_at.desc(), HeldClaim.id.desc())
    return paginate(db, stmt, page, scalars=True)
