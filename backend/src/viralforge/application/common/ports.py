"""Puertos de la capa de aplicación.

Todo lo que un caso de uso necesita del mundo exterior pasa por aquí. Ningún
caso de uso importa `infrastructure`, ni lee `Settings`, ni llama a
`datetime.now()`.

Lo del reloj no es purismo: un caso de uso que consulta el reloj del sistema no
se puede testear determinísticamente, y aquí hay expiraciones de token de por
medio. `ClockPort` convierte "esperar 15 minutos" en un parámetro del test.
"""

from __future__ import annotations

import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timedelta
from types import TracebackType
from typing import Self

from viralforge.domain.identity.repositories import (
    PermissionRepository,
    RefreshTokenRepository,
    RoleRepository,
    UserRepository,
)


class ClockPort(ABC):
    @abstractmethod
    def now(self) -> datetime:
        """Ahora, siempre con tzinfo=UTC."""


class IdGeneratorPort(ABC):
    @abstractmethod
    def new_id(self) -> uuid.UUID: ...


class PasswordHasherPort(ABC):
    """El hashing vive aquí, no en el dominio: es un detalle criptográfico que
    cambia con el tiempo (bcrypt hoy, argon2 mañana)."""

    @abstractmethod
    def hash(self, plain: str) -> str: ...

    @abstractmethod
    def verify(self, plain: str, hashed: str) -> bool:
        """No debe lanzar ante un hash corrupto: devuelve False.

        Un hash ilegible en la base de datos no puede tumbar el login de todos.
        """

    @abstractmethod
    def needs_rehash(self, hashed: str) -> bool:
        """True si el hash se generó con parámetros más débiles que los actuales."""


@dataclass(frozen=True, slots=True)
class AccessTokenClaims:
    subject: uuid.UUID
    permissions: tuple[str, ...]
    expires_at: datetime
    jti: uuid.UUID


class TokenServicePort(ABC):
    @abstractmethod
    def issue_access_token(
        self, *, user_id: uuid.UUID, permissions: tuple[str, ...], now: datetime
    ) -> tuple[str, datetime]:
        """Devuelve (token, expires_at)."""

    @abstractmethod
    def decode_access_token(self, token: str) -> AccessTokenClaims:
        """Lanza `AuthenticationError` si el token es inválido, expirado o ajeno."""

    @abstractmethod
    def generate_refresh_token(self) -> str:
        """Un secreto opaco de alta entropía. No es un JWT: no lleva claims y se
        revoca del lado servidor, que es justo lo que un JWT no permite."""

    @abstractmethod
    def hash_refresh_token(self, token: str) -> str:
        """Hash determinista (SHA-256) para poder buscarlo por índice.

        Aquí sí queremos determinismo, al revés que con las contraseñas: sin él
        no hay lookup posible. Es seguro porque el token ya es aleatorio de 256
        bits — no hay diccionario que atacar."""

    @property
    @abstractmethod
    def refresh_ttl(self) -> timedelta: ...


class UnitOfWork(ABC):
    """Una transacción, un `async with`.

    Los repositorios cuelgan de la UoW para que compartan sesión: sin eso,
    "guardar el usuario y revocar sus tokens" serían dos transacciones y un
    fallo entre ambas dejaría el sistema a medias.
    """

    users: UserRepository
    roles: RoleRepository
    permissions: PermissionRepository
    refresh_tokens: RefreshTokenRepository

    @abstractmethod
    async def __aenter__(self) -> Self: ...

    @abstractmethod
    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        """Commit si no hubo excepción, rollback si la hubo. Sin excepciones."""

    @abstractmethod
    async def commit(self) -> None: ...

    @abstractmethod
    async def rollback(self) -> None: ...
