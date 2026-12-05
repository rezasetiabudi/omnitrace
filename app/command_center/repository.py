from datetime import datetime

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models import Inventory, Location

# Sales = POS transactions + online orders that are FULFILLED.
# Orders have no fulfilled_at, so created_at is used as an approximation.
UNITS_SOLD_SQL = text(
    """
    SELECT location_id, sku, SUM(qty)::int AS qty FROM (
        SELECT t.outlet_id AS location_id, i->>'sku' AS sku, (i->>'qty')::int AS qty
        FROM pos_transactions t
        CROSS JOIN LATERAL jsonb_array_elements(t.items) i
        WHERE t.occurred_at >= :since
        UNION ALL
        SELECT oi.location_id, oi.sku, oi.qty
        FROM order_items oi JOIN orders o ON o.id = oi.order_id
        WHERE o.status = 'FULFILLED' AND o.created_at >= :since
    ) s
    GROUP BY location_id, sku
    """
)


def list_stock_rows(db: Session) -> list[tuple[Inventory, Location]]:
    stmt = (
        select(Inventory, Location)
        .join(Location, Location.id == Inventory.location_id)
        .order_by(Location.id, Inventory.sku)
    )
    return [(inv, loc) for inv, loc in db.execute(stmt)]


def units_sold_since(db: Session, since: datetime) -> dict[tuple[int, str], int]:
    rows = db.execute(UNITS_SOLD_SQL, {"since": since})
    return {(r.location_id, r.sku): r.qty for r in rows}
