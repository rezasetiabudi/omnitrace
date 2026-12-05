"""Query-parameter enums built from the model constants (single source of truth).

Using Enum in a FastAPI signature makes an invalid value a 422 automatically.
"""

from enum import Enum

from app import models


def _str_enum(name: str, values: tuple[str, ...]) -> type[Enum]:
    return Enum(name, {v: v for v in values}, type=str)


SerialStatus = _str_enum("SerialStatus", models.SERIAL_STATUSES)
SerialLevel = _str_enum("SerialLevel", models.SERIAL_LEVELS)
ScanSource = _str_enum("ScanSource", models.SCAN_SOURCES)
ScanResult = _str_enum("ScanResult", models.SCAN_RESULTS)
LocationType = _str_enum("LocationType", models.LOCATION_TYPES)
OrderChannel = _str_enum("OrderChannel", models.ORDER_CHANNELS)
OrderStatus = _str_enum("OrderStatus", models.ORDER_STATUSES)
HeldClaimStatus = _str_enum("HeldClaimStatus", models.HELD_CLAIM_STATUSES)
