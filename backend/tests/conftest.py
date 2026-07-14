"""Fixtures compartidas.

La API se prueba contra SQLite en memoria, no contra Postgres. Es el retorno de
la inversión en puertos: los tests corren en segundos, sin Docker, en cualquier
máquina y en CI. Los índices parciales de Postgres no existen en SQLite, así que
las unicidades condicionales se verifican en los tests de dominio, no aquí.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from viralforge.application.identity.use_cases import BootstrapIdentity
from viralforge.config import (
    APISettings,
    DatabaseSettings,
    Environment,
    LoggingSettings,
    SecuritySettings,
    Settings,
)
from viralforge.infrastructure.clock import FixedClock, SystemClock
from viralforge.infrastructure.db.base import Base
from viralforge.infrastructure.db.unit_of_work import SqlAlchemyUnitOfWork
from viralforge.infrastructure.security import BcryptPasswordHasher, JwtTokenService
from viralforge.interfaces.api.app import create_app

# example.com y no *.local / *.test: esos son dominios de uso especial (RFC 2606)
# y EmailStr los rechaza, así que el login fallaría con un 422 desconcertante.
# `example.com` tiene TLD `com` y pasa la validación sin problema.
ADMIN_EMAIL = "admin@example.com"
ADMIN_PASSWORD = "testpass123"


@pytest.fixture
def settings() -> Settings:
    return Settings(
        environment=Environment.CI,
        db=DatabaseSettings(),
        security=SecuritySettings(
            secret_key="test-secret-key-that-is-long-enough-for-tests",  # type: ignore[arg-type]
            bcrypt_rounds=4,  # el mínimo: bcrypt con coste 12 haría los tests inusables
            bootstrap_admin_email=ADMIN_EMAIL,
            bootstrap_admin_password=ADMIN_PASSWORD,  # type: ignore[arg-type]
        ),
        api=APISettings(cors_origins=[]),
        logging=LoggingSettings(level="WARNING", json_format=False),
    )


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(datetime(2026, 7, 14, 12, 0, 0, tzinfo=UTC))


@pytest.fixture
async def session_factory() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    yield async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    await engine.dispose()


@pytest.fixture
def uow(session_factory: async_sessionmaker[AsyncSession]) -> SqlAlchemyUnitOfWork:
    return SqlAlchemyUnitOfWork(session_factory)


@pytest.fixture
def hasher() -> BcryptPasswordHasher:
    return BcryptPasswordHasher(rounds=4)


@pytest.fixture
def tokens(settings: Settings) -> JwtTokenService:
    return JwtTokenService(settings.security)


@pytest.fixture
async def app(
    settings: Settings,
    session_factory: async_sessionmaker[AsyncSession],
    hasher: BcryptPasswordHasher,
):
    """App con la base ya sembrada y el lifespan desactivado.

    El lifespan construiría su propio engine contra Postgres; aquí inyectamos la
    session factory de SQLite directamente en app.state.
    """
    application = create_app(settings)
    application.state.session_factory = session_factory
    application.state.bootstrap_enabled = False

    await BootstrapIdentity(
        uow=SqlAlchemyUnitOfWork(session_factory),
        hasher=hasher,
        clock=SystemClock(),
    ).execute(admin_email=ADMIN_EMAIL, admin_password=ADMIN_PASSWORD)

    return application


@pytest.fixture
async def client(app) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


@pytest.fixture
async def admin_tokens(client: AsyncClient) -> dict[str, str]:
    r = await client.post(
        "/api/v1/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD}
    )
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
async def auth_headers(admin_tokens: dict[str, str]) -> dict[str, str]:
    return {"Authorization": f"Bearer {admin_tokens['access_token']}"}


@pytest.fixture
def user_id() -> uuid.UUID:
    return uuid.uuid4()
