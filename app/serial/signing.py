import hashlib
import hmac

from app.config import HMAC_SECRET

SIGNATURE_LENGTH = 16  # hex char; 64 bit cukup untuk mencegah tebak-tebakan


class InvalidSignature(Exception):
    pass


def _signature(code: str) -> str:
    digest = hmac.new(HMAC_SECRET.encode(), code.encode(), hashlib.sha256)
    return digest.hexdigest()[:SIGNATURE_LENGTH]


def sign(code: str) -> str:
    """Isi QR = kode serial + tanda tangan. Dicetak di stiker hologram."""
    return f"{code}.{_signature(code)}"


def verify(qr: str) -> str:
    """Return kode serial kalau tanda tangan valid, selain itu InvalidSignature.

    Dipanggil sebelum query DB apa pun: QR palsu tidak boleh membebani
    database, dan kode yang dikarang tidak bisa lolos tanpa secret.
    """
    code, _, signature = qr.rpartition(".")
    if not code or not hmac.compare_digest(signature, _signature(code)):
        raise InvalidSignature("Tanda tangan QR tidak valid")
    return code
