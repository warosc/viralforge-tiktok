"""Manejo global de errores — RFC 7807 (`application/problem+json`).

Un solo sitio traduce excepciones de dominio a HTTP. Por eso ningún endpoint
necesita try/except: si ves uno, este mapeo se hizo mal (arquitectura.md §13).

El frontend obtiene un único *shape* de error y por tanto un único manejador.
"""

from __future__ import annotations

from typing import Any

import structlog
from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from viralforge.domain.common.errors import (
    AuthenticationError,
    ConflictError,
    DomainError,
    InvalidStateTransitionError,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from viralforge.infrastructure.logging import correlation_id

_log = structlog.get_logger(__name__)

CONTENT_TYPE = "application/problem+json"

# El orden importa: se busca la primera superclase que encaje, así que las
# subclases van antes que sus padres.
_STATUS_BY_ERROR: tuple[tuple[type[DomainError], int], ...] = (
    (InvalidStateTransitionError, status.HTTP_409_CONFLICT),
    (ConflictError, status.HTTP_409_CONFLICT),
    (NotFoundError, status.HTTP_404_NOT_FOUND),
    (ValidationError, status.HTTP_422_UNPROCESSABLE_CONTENT),
    (AuthenticationError, status.HTTP_401_UNAUTHORIZED),
    (PermissionDeniedError, status.HTTP_403_FORBIDDEN),
)


def _status_for(exc: DomainError) -> int:
    for error_type, code in _STATUS_BY_ERROR:
        if isinstance(exc, error_type):
            return code
    return status.HTTP_400_BAD_REQUEST


def _problem(
    *,
    status_code: int,
    title: str,
    detail: str,
    code: str,
    request: Request,
    extra: dict[str, Any] | None = None,
) -> JSONResponse:
    body: dict[str, Any] = {
        "type": f"https://viralforge.dev/errors/{code}",
        "title": title,
        "status": status_code,
        "detail": detail,
        "code": code,
        "instance": str(request.url.path),
    }
    if cid := correlation_id.get():
        # Que el usuario pueda decir "me falló con este id" y sea localizable.
        body["correlation_id"] = cid
    if extra:
        body.update(extra)

    headers = {}
    if status_code == status.HTTP_401_UNAUTHORIZED:
        headers["WWW-Authenticate"] = "Bearer"

    return JSONResponse(
        status_code=status_code, content=body, media_type=CONTENT_TYPE, headers=headers
    )


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def _domain(request: Request, exc: DomainError) -> JSONResponse:
        status_code = _status_for(exc)
        # 4xx es el sistema funcionando: se registra a info, no a error. Si no,
        # cada contraseña mal tecleada ensucia las alertas.
        _log.info(
            "domain_error",
            code=exc.code,
            status=status_code,
            path=request.url.path,
            detail=exc.message,
        )
        return _problem(
            status_code=status_code,
            title=exc.code.replace("_", " ").capitalize(),
            detail=exc.message,
            code=exc.code,
            request=request,
            extra={"details": exc.details} if exc.details else None,
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        return _problem(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            title="Datos inválidos",
            detail="La petición no cumple el esquema esperado",
            code="request_validation_error",
            request=request,
            extra={
                "errors": [
                    {"field": ".".join(str(p) for p in e["loc"][1:]), "message": e["msg"]}
                    for e in exc.errors()
                ]
            },
        )

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        # Lo único que se registra a error: nadie previó esto.
        _log.exception("unhandled_error", path=request.url.path, error=str(exc))
        return _problem(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            title="Error interno",
            # Sin str(exc): un stack trace o un mensaje del driver de Postgres
            # filtra estructura interna a quien esté probando la API.
            detail="Ocurrió un error inesperado. Revisa los logs con el correlation_id.",
            code="internal_error",
            request=request,
        )
