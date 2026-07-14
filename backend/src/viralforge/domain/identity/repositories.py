"""Puertos de repositorio (Repository Pattern).

El dominio declara *qué* necesita persistir; `infrastructure` decide *cómo*.
Estas interfaces son la razón por la que el dominio se testea sin Postgres.

Los repositorios devuelven y aceptan **entidades**, nunca filas ni DTOs. Un
repositorio que devuelve dicts no es un repositorio, es un cliente SQL con otro
nombre.
"""

from __future__ import annotations

import uuid
from abc import ABC, abstractmethod
from datetime import datetime

from viralforge.domain.identity.entities import Permission, RefreshToken, Role, User
from viralforge.domain.identity.value_objects import Email, PermissionCode


class UserRepository(ABC):
    @abstractmethod
    async def get(self, user_id: uuid.UUID) -> User | None:
        """Devuelve el usuario con sus roles y permisos cargados."""

    @abstractmethod
    async def get_by_email(self, email: Email) -> User | None: ...

    @abstractmethod
    async def exists_by_email(self, email: Email) -> bool: ...

    @abstractmethod
    async def add(self, user: User) -> None: ...

    @abstractmethod
    async def update(self, user: User) -> None: ...

    @abstractmethod
    async def list(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        include_deleted: bool = False,
    ) -> list[User]: ...

    @abstractmethod
    async def count(self, *, include_deleted: bool = False) -> int: ...


class RoleRepository(ABC):
    @abstractmethod
    async def get(self, role_id: uuid.UUID) -> Role | None: ...

    @abstractmethod
    async def get_by_name(self, name: str) -> Role | None: ...

    @abstractmethod
    async def add(self, role: Role) -> None: ...

    @abstractmethod
    async def update(self, role: Role) -> None: ...

    @abstractmethod
    async def list(self, *, include_deleted: bool = False) -> list[Role]: ...


class PermissionRepository(ABC):
    @abstractmethod
    async def get_by_code(self, code: PermissionCode) -> Permission | None: ...

    @abstractmethod
    async def add(self, permission: Permission) -> None: ...

    @abstractmethod
    async def list(self) -> list[Permission]: ...


class RefreshTokenRepository(ABC):
    @abstractmethod
    async def get_by_hash(self, token_hash: str) -> RefreshToken | None: ...

    @abstractmethod
    async def add(self, token: RefreshToken) -> None: ...

    @abstractmethod
    async def update(self, token: RefreshToken) -> None: ...

    @abstractmethod
    async def revoke_family(self, family_id: uuid.UUID, *, at: datetime) -> int:
        """Revoca de golpe toda la familia. Devuelve cuántos tokens tumbó.

        Es la respuesta a un reuso detectado, así que tiene que ser una sola
        sentencia: cargar la familia entera para revocarla una por una abre una
        ventana en la que el atacante sigue rotando.
        """

    @abstractmethod
    async def revoke_all_for_user(self, user_id: uuid.UUID, *, at: datetime) -> int:
        """Logout global. Devuelve cuántos tokens revocó."""
