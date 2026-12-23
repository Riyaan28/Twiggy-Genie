"""Central FastAPI exception handlers returning the canonical error envelope (SRS Ch 37)."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.context import current_request_id
from app.core.errors import AppError, ErrorCode
from app.core.logging import get_logger

logger = get_logger("app.errors")


def _request_id(request: Request) -> str | None:
    return getattr(request.state, "request_id", None) or current_request_id.get()


def register_exception_handlers(app: FastAPI) -> None:
    """Register canonical exception handlers on the FastAPI app."""

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        req_id = _request_id(request)
        logger.info(
            "app_error",
            code=exc.code.value,
            http_status=exc.http_status,
            route=request.url.path,
            request_id=req_id,
        )
        headers: dict[str, str] = {}
        if exc.code == ErrorCode.UNAUTHENTICATED:
            headers["WWW-Authenticate"] = "Bearer"
        if exc.code == ErrorCode.RATE_LIMITED:
            headers["Retry-After"] = str(exc.details.get("retry_after", 60))
        return JSONResponse(
            status_code=exc.http_status, content=exc.to_payload(req_id), headers=headers
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        req_id = _request_id(request)
        fields = [".".join(str(part) for part in err.get("loc", ())) for err in exc.errors()]
        app_err = AppError(ErrorCode.VALIDATION_ERROR, details={"fields": fields})
        return JSONResponse(status_code=app_err.http_status, content=app_err.to_payload(req_id))

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        req_id = _request_id(request)
        if exc.status_code == 404:
            code = ErrorCode.NOT_FOUND
        elif exc.status_code == 401:
            code = ErrorCode.UNAUTHENTICATED
        elif exc.status_code == 413:
            code = ErrorCode.PAYLOAD_TOO_LARGE
        elif exc.status_code == 429:
            code = ErrorCode.RATE_LIMITED
        else:
            code = (
                ErrorCode.INTERNAL_ERROR if exc.status_code >= 500 else ErrorCode.VALIDATION_ERROR
            )
        app_err = AppError(code, http_status=exc.status_code)
        return JSONResponse(
            status_code=exc.status_code,
            content=app_err.to_payload(req_id),
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        req_id = _request_id(request)
        logger.error(
            "unhandled_exception",
            code=ErrorCode.INTERNAL_ERROR.value,
            http_status=500,
            route=request.url.path,
            request_id=req_id,
            exc_info=exc,
        )
        app_err = AppError(ErrorCode.INTERNAL_ERROR)
        return JSONResponse(status_code=500, content=app_err.to_payload(req_id))
