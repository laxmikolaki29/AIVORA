"""Custom exception classes and global FastAPI exception handlers."""

import logging

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)


class AivoraError(Exception):
    """Base application exception."""

    def __init__(
        self,
        message: str,
        status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR,
        code: str = "internal_error",
    ):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


class ConfigurationError(AivoraError):
    """Raised when required backend environment configuration is missing or invalid."""

    def __init__(self, message: str, code: str = "configuration_error"):
        super().__init__(message, status_code=status.HTTP_503_SERVICE_UNAVAILABLE, code=code)


class NotFoundError(AivoraError):
    """Raised when a requested resource does not exist."""

    def __init__(self, message: str = "Resource not found.", code: str = "not_found"):
        super().__init__(message, status_code=status.HTTP_404_NOT_FOUND, code=code)


class ForbiddenError(AivoraError):
    """Raised when a caller attempts to access a resource owned by another user."""

    def __init__(
        self,
        message: str = "You do not have permission to access this resource.",
        code: str = "forbidden",
    ):
        super().__init__(message, status_code=status.HTTP_403_FORBIDDEN, code=code)


class BadRequestError(AivoraError):
    """Raised for invalid client input or unsupported files."""

    def __init__(self, message: str, code: str = "bad_request"):
        super().__init__(message, status_code=status.HTTP_400_BAD_REQUEST, code=code)


class ConflictError(AivoraError):
    """Raised when an operation conflicts with existing state (e.g., duplicate document)."""

    def __init__(self, message: str, code: str = "conflict"):
        super().__init__(message, status_code=status.HTTP_409_CONFLICT, code=code)


class ExternalServiceError(AivoraError):
    """Raised when Google Gemini or Supabase vector operations fail."""

    def __init__(
        self,
        message: str,
        code: str = "external_service_error",
        status_code: int = status.HTTP_502_BAD_GATEWAY,
    ):
        super().__init__(message, status_code=status_code, code=code)


def register_exception_handlers(app: FastAPI) -> None:
    """Attach consistent JSON exception handlers to the FastAPI app."""

    @app.exception_handler(AivoraError)
    async def aivora_error_handler(_request: Request, exc: AivoraError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": exc.code, "message": exc.message}},
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
        details = [
            {
                "field": ".".join(str(part) for part in err.get("loc", [])),
                "message": err.get("msg", "Invalid value"),
            }
            for err in exc.errors()
        ]
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={
                "error": {
                    "code": "validation_error",
                    "message": "Request validation failed.",
                    "details": details,
                }
            },
        )

    @app.exception_handler(Exception)
    async def unhandled_error_handler(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled server error: %s", type(exc).__name__)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "error": {
                    "code": "internal_error",
                    "message": "An unexpected internal error occurred.",
                }
            },
        )
