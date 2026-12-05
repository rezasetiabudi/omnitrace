import hashlib
import hmac

from app.config import HMAC_SECRET

SIGNATURE_LENGTH = 16  # hex chars; 64 bits is enough to prevent guessing


class InvalidSignature(Exception):
    pass


def _signature(code: str) -> str:
    digest = hmac.new(HMAC_SECRET.encode(), code.encode(), hashlib.sha256)
    return digest.hexdigest()[:SIGNATURE_LENGTH]


def sign(code: str) -> str:
    """QR payload = serial code + signature. Printed on the hologram sticker."""
    return f"{code}.{_signature(code)}"


def verify(qr: str) -> str:
    """Return the serial code if the signature is valid, otherwise raise InvalidSignature.

    Called before any DB query: a fake QR must not burden the
    database, and an invented code cannot pass without the secret.
    """
    code, _, signature = qr.rpartition(".")
    if not code or not hmac.compare_digest(signature, _signature(code)):
        raise InvalidSignature("Tanda tangan QR tidak valid")
    return code
