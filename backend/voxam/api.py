import hashlib
import re
import secrets
from http import HTTPStatus
from typing import Annotated, Any

from fastapi import Body, Request, Response
from fastapi.responses import JSONResponse
from pydantic import StrictInt, StrictStr, TypeAdapter, ValidationError

JsonBody = Annotated[dict[str, Any], Body()]
INT_MAX = 2**31 - 1
string_type = TypeAdapter(StrictStr)
integer_type = TypeAdapter(StrictInt)


class ApiError(Exception):
    def __init__(self, status, detail=None):
        super().__init__(detail)
        self.status = status
        self.detail = detail


def problem(request, status, detail=None, headers=None):
    title = HTTPStatus(status).phrase
    content = {"type": "about:blank", "title": title, "status": status, "instance": request.url.path}
    if detail is not None:
        content["detail"] = detail
    return JSONResponse(
        content,
        status_code=status, media_type="application/problem+json", headers=headers,
    )


def bad(detail):
    return ApiError(400, detail)


def conflict(detail):
    return ApiError(409, detail)


def missing():
    return ApiError(404, "This item is unavailable.")


def required(value, error=missing):
    if value is None:
        raise error()
    return value


def user(request: Request, *roles):
    account = request.state.account
    if account is None:
        raise ApiError(401)
    if roles and account.role not in roles:
        raise ApiError(403)
    return account


def token(size):
    return secrets.token_hex(size)


def digest(value):
    return hashlib.sha256(value).hexdigest()


def hash_text(value):
    return digest(value.encode())


def java_length(value):
    return len(value.encode("utf-16-le", errors="surrogatepass")) // 2


def java_strip(value):
    return re.sub(r"^[\t-\r\x1c-\x20\u1680\u2000-\u2006\u2008-\u200a\u2028\u2029\u205f\u3000]+|[\t-\r\x1c-\x20\u1680\u2000-\u2006\u2008-\u200a\u2028\u2029\u205f\u3000]+$", "", value)


def field(body, key, maximum):
    try:
        value = string_type.validate_python(body.get(key))
    except ValidationError:
        raise bad(f"Enter a valid {key}.") from None
    stripped = java_strip(value)
    if not stripped or java_length(value) > maximum:
        raise bad(f"Enter a valid {key}.")
    return stripped


def number(body, key, minimum, maximum):
    try:
        value = integer_type.validate_python(body.get(key))
        if minimum <= value <= maximum:
            return value
    except ValidationError:
        pass
    raise bad(f"{key} must be an integer between {minimum} and {maximum}.")


def empty():
    return Response(status_code=200)
