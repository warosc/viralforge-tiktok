"""DTOs de la capa de aplicación.

Son dataclasses, no modelos de Pydantic: `application` no debe conocer el
framework de validación del borde. La API tiene sus propios schemas y traduce.

Sí, hoy los campos casi coinciden. Eso no es duplicación que haya que eliminar
(arquitectura.md §2, DRY): acoplar el contrato HTTP al contrato interno es lo
que convierte "renombrar un campo de la API" en un cambio de dominio.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from viralforge.domain.identity.entities import Role, User

# --------------------------------------------------------------------- entrada


@dataclass(frozen=True, slots=True)
class RegisterUserCommand:
    email: str
    password: str
    full_name: str
    role_names: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class AuthenticateCommand:
    email: str
    password: str


@dataclass(frozen=True, slots=True)
class RefreshCommand:
    refresh_token: str


@dataclass(frozen=True, slots=True)
class CreateRoleCommand:
    name: str
    description: str
    permission_codes: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class AssignRolesCommand:
    user_id: uuid.UUID
    role_names: tuple[str, ...]


# --------------------------------------------------------------------- salida


@dataclass(frozen=True, slots=True)
class TokenPairView:
    access_token: str
    refresh_token: str
    expires_at: datetime
    token_type: str = "bearer"


@dataclass(frozen=True, slots=True)
class RoleView:
    id: uuid.UUID
    name: str
    description: str
    permissions: tuple[str, ...]
    is_system: bool

    @classmethod
    def of(cls, role: Role) -> RoleView:
        return cls(
            id=role.id,
            name=role.name,
            description=role.description,
            permissions=tuple(sorted(str(p) for p in role.permissions)),
            is_system=role.is_system,
        )


@dataclass(frozen=True, slots=True)
class UserView:
    id: uuid.UUID
    email: str
    full_name: str
    is_active: bool
    roles: tuple[RoleView, ...]
    permissions: tuple[str, ...]
    created_at: datetime
    updated_at: datetime

    @classmethod
    def of(cls, user: User) -> UserView:
        return cls(
            id=user.id,
            email=str(user.email),
            full_name=user.full_name,
            is_active=user.is_active,
            roles=tuple(sorted((RoleView.of(r) for r in user.roles), key=lambda r: r.name)),
            permissions=tuple(sorted(str(p) for p in user.permissions)),
            created_at=user.created_at,
            updated_at=user.updated_at,
        )


@dataclass(frozen=True, slots=True)
class PageView:
    items: tuple[UserView, ...]
    total: int
    limit: int
    offset: int
