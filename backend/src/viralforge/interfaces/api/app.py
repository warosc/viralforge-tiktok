"""Composición de la aplicación FastAPI."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from viralforge.application.identity.use_cases import BootstrapIdentity
from viralforge.config import Settings, get_settings
from viralforge.infrastructure.clock import SystemClock
from viralforge.infrastructure.db.session import build_engine, build_session_factory
from viralforge.infrastructure.db.unit_of_work import SqlAlchemyUnitOfWork
from viralforge.infrastructure.logging import configure_logging
from viralforge.infrastructure.security import BcryptPasswordHasher
from viralforge.interfaces.api import v1
from viralforge.interfaces.api.errors import register_exception_handlers
from viralforge.interfaces.api.middleware import AccessLogMiddleware, CorrelationIdMiddleware

_log = structlog.get_logger(__name__)

_DESCRIPTION = """
API de **ViralForge AI**.

Esta es la **fase 2**: backend base. Todavía no hay IA ni video —
esos módulos llegan en las fases 4 a 8.

### Autenticación

1. `POST /api/v1/auth/login` con email y contraseña → par de tokens.
2. Manda el access token en `Authorization: Bearer <token>`.
3. Cuando expire (15 min), `POST /api/v1/auth/refresh`.

El refresh token **vale un solo uso**: cada refresh devuelve uno nuevo y anula el
anterior. Reusar uno ya canjeado se interpreta como robo y revoca todas las
sesiones de esa cadena.

### Errores

Formato único RFC 7807 (`application/problem+json`). El campo `code` es estable y
apto para ramificar en el cliente; `detail` es texto para humanos.
"""


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings

    engine = build_engine(settings.db)
    app.state.engine = engine
    app.state.session_factory = build_session_factory(engine)

    _log.info(
        "app.starting",
        environment=str(settings.environment),
        version=settings.api.version,
    )

    # Semilla idempotente: sin esto una instalación nueva no tiene por dónde entrar.
    # No migra el esquema — de eso se encarga Alembic antes de arrancar (ver
    # docker-entrypoint.sh). Mezclar ambas cosas hace que N réplicas migren a la vez.
    if getattr(app.state, "bootstrap_enabled", True):
        try:
            await BootstrapIdentity(
                uow=SqlAlchemyUnitOfWork(app.state.session_factory),
                hasher=BcryptPasswordHasher(rounds=settings.security.bcrypt_rounds),
                clock=SystemClock(),
            ).execute(
                admin_email=settings.security.bootstrap_admin_email,
                admin_password=settings.security.bootstrap_admin_password.get_secret_value(),
            )
        except Exception as exc:  # noqa: BLE001
            # Que no arranque la API por un fallo de semilla es peor que arrancar
            # sin sembrar: el health check lo dirá y el operador podrá mirar.
            _log.error("bootstrap.failed", error=str(exc))

    yield

    await engine.dispose()
    _log.info("app.stopped")


def create_app(settings: Settings | None = None) -> FastAPI:
    """Factory de la app.

    Recibe `settings` para que los tests puedan inyectar su configuración sin
    tocar el entorno del proceso.
    """
    settings = settings or get_settings()
    configure_logging(settings.logging)

    app = FastAPI(
        title=settings.api.title,
        version=settings.api.version,
        description=_DESCRIPTION,
        lifespan=lifespan,
        # En producción la superficie pública no incluye el esquema de la API.
        docs_url=f"{settings.api.prefix}/docs" if settings.api.docs_enabled else None,
        redoc_url=f"{settings.api.prefix}/redoc" if settings.api.docs_enabled else None,
        openapi_url=f"{settings.api.prefix}/openapi.json" if settings.api.docs_enabled else None,
        swagger_ui_parameters={"persistAuthorization": True},
    )
    app.state.settings = settings

    app.add_middleware(AccessLogMiddleware)
    app.add_middleware(CorrelationIdMiddleware)  # el más externo: el id debe existir ya

    if settings.api.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.api.cors_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
            expose_headers=["X-Correlation-ID"],
        )

    register_exception_handlers(app)
    app.include_router(v1.router, prefix=settings.api.prefix)

    return app


app = create_app()
