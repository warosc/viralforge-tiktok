"""Schemas HTTP (Pydantic).

Contrato de la API, distinto del DTO de aplicación a propósito. Que hoy se
parezcan no invita a fusionarlos: el día que la API necesite renombrar un campo o
aceptar dos formatos, ese cambio debe morir aquí y no llegar al dominio.

Los `examples` no son adorno: alimentan Swagger y son la documentación que
realmente se lee.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from viralforge.application.identity.dto import PageView, RoleView, TokenPairView, UserView


class _Schema(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")


# --------------------------------------------------------------------- entrada


class LoginRequest(_Schema):
    email: EmailStr = Field(examples=["admin@viralforge.local"])
    password: str = Field(min_length=1, examples=["admin12345"])


class RefreshRequest(_Schema):
    refresh_token: str = Field(min_length=1)


class RegisterUserRequest(_Schema):
    email: EmailStr
    password: str = Field(min_length=10, max_length=128, examples=["unaClave123"])
    full_name: str = Field(min_length=1, max_length=255, examples=["Ada Lovelace"])
    role_names: list[str] = Field(default_factory=list, examples=[["admin"]])


class AssignRolesRequest(_Schema):
    role_names: list[str] = Field(examples=[["admin"]])


class CreateRoleRequest(_Schema):
    name: str = Field(min_length=1, max_length=64, examples=["editor"])
    description: str = Field(default="", max_length=255)
    permission_codes: list[str] = Field(
        default_factory=list, examples=[["users:read", "roles:read"]]
    )


# --------------------------------------------------------------------- salida


class TokenPairResponse(_Schema):
    access_token: str
    refresh_token: str
    token_type: str
    expires_at: datetime

    @classmethod
    def of(cls, v: TokenPairView) -> TokenPairResponse:
        return cls(
            access_token=v.access_token,
            refresh_token=v.refresh_token,
            token_type=v.token_type,
            expires_at=v.expires_at,
        )


class RoleResponse(_Schema):
    id: uuid.UUID
    name: str
    description: str
    permissions: list[str]
    is_system: bool

    @classmethod
    def of(cls, v: RoleView) -> RoleResponse:
        return cls(
            id=v.id,
            name=v.name,
            description=v.description,
            permissions=list(v.permissions),
            is_system=v.is_system,
        )


class UserResponse(_Schema):
    id: uuid.UUID
    email: str
    full_name: str
    is_active: bool
    roles: list[RoleResponse]
    permissions: list[str]
    created_at: datetime
    updated_at: datetime

    @classmethod
    def of(cls, v: UserView) -> UserResponse:
        return cls(
            id=v.id,
            email=v.email,
            full_name=v.full_name,
            is_active=v.is_active,
            roles=[RoleResponse.of(r) for r in v.roles],
            permissions=list(v.permissions),
            created_at=v.created_at,
            updated_at=v.updated_at,
        )


class UserPageResponse(_Schema):
    items: list[UserResponse]
    total: int
    limit: int
    offset: int

    @classmethod
    def of(cls, v: PageView) -> UserPageResponse:
        return cls(
            items=[UserResponse.of(u) for u in v.items],
            total=v.total,
            limit=v.limit,
            offset=v.offset,
        )


class ProblemResponse(_Schema):
    """Formato único de error (RFC 7807). Documentado para que Swagger lo muestre."""

    model_config = ConfigDict(extra="allow")

    type: str
    title: str
    status: int
    detail: str
    code: str
    instance: str


class HealthResponse(_Schema):
    status: str
    version: str
    environment: str
    database: str
