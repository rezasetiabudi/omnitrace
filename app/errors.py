class DomainError(Exception):
    status_code = 400
    code = "DOMAIN_ERROR"


class NotFound(DomainError):
    status_code = 404
    code = "NOT_FOUND"


class OutOfStock(DomainError):
    status_code = 409
    code = "OUT_OF_STOCK"


class InvalidTransition(DomainError):
    status_code = 409
    code = "INVALID_TRANSITION"


class OrderExpired(DomainError):
    status_code = 409
    code = "ORDER_EXPIRED"


class Conflict(DomainError):
    status_code = 409
    code = "CONFLICT"


class BadRequest(DomainError):
    status_code = 400
    code = "BAD_REQUEST"


class BadSignature(DomainError):
    status_code = 400
    code = "BAD_SIGNATURE"
