"""Common error format (SDD Table 6.2). Raise ApiError anywhere; handlers shape the response."""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.contracts.common import ErrorBody, ErrorResponse, FieldError


class ApiError(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        fields: list[FieldError] | None = None,
        retryable: bool | None = None,
        extra: dict | None = None,
    ):
        self.status, self.code, self.message = status, code, message
        self.fields, self.retryable, self.extra = fields, retryable, extra or {}


def _body(err: ErrorBody, extra: dict | None = None) -> dict:
    data = ErrorResponse(error=err).model_dump(exclude_none=True)
    if extra:
        data["error"].update(extra)
    return data


def install(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api(_: Request, exc: ApiError):
        err = ErrorBody(code=exc.code, message=exc.message, fields=exc.fields, retryable=exc.retryable)
        return JSONResponse(_body(err, exc.extra), status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        fields = [
            FieldError(field=".".join(str(p) for p in e["loc"][1:]) or str(e["loc"][0]), message=e["msg"])
            for e in exc.errors()
        ]
        err = ErrorBody(code="VALIDATION_ERROR", message="입력값을 확인해 주세요.", fields=fields)
        return JSONResponse(_body(err), status_code=400)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException):
        code = {404: "NOT_FOUND", 401: "TOKEN_INVALID", 403: "FORBIDDEN"}.get(exc.status_code, "ERROR")
        return JSONResponse(_body(ErrorBody(code=code, message=str(exc.detail))), status_code=exc.status_code)
