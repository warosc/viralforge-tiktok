"""Logging estructurado con structlog.

El `correlation_id` viaja por contextvars desde el middleware HTTP hasta el
último log de la petición, sin que nadie tenga que pasarlo como parámetro
(arquitectura.md §13). Cuando en la fase 5 esto cruce a las tareas Celery, el id
ya está listo para viajar en el mensaje.
"""

from __future__ import annotations

import logging
import sys
from contextvars import ContextVar

import structlog

from viralforge.config import LoggingSettings

correlation_id: ContextVar[str | None] = ContextVar("correlation_id", default=None)


def _inject_correlation_id(
    _logger: object, _name: str, event_dict: structlog.types.EventDict
) -> structlog.types.EventDict:
    cid = correlation_id.get()
    if cid is not None:
        event_dict["correlation_id"] = cid
    return event_dict


def configure_logging(settings: LoggingSettings) -> None:
    level = getattr(logging, settings.level)

    shared: list[structlog.types.Processor] = [
        structlog.contextvars.merge_contextvars,
        _inject_correlation_id,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.UnicodeDecoder(),
    ]

    if settings.json_format:
        renderer: structlog.types.Processor = structlog.processors.JSONRenderer()
    else:
        renderer = structlog.dev.ConsoleRenderer(colors=True)

    structlog.configure(
        processors=[*shared, structlog.processors.format_exc_info, renderer],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        logger_factory=structlog.PrintLoggerFactory(file=sys.stdout),
        cache_logger_on_first_use=True,
    )

    # Que los logs de uvicorn/sqlalchemy no salgan con otro formato: en producción
    # todo va a un colector que espera una sola forma de línea.
    logging.basicConfig(format="%(message)s", stream=sys.stdout, level=level, force=True)
    for noisy in ("uvicorn", "uvicorn.error", "uvicorn.access", "sqlalchemy.engine"):
        logging.getLogger(noisy).handlers.clear()
        logging.getLogger(noisy).propagate = True
