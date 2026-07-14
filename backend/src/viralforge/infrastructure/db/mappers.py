"""Traducción modelo ORM ↔ entidad de dominio.

Este archivo es el peaje de mantener el dominio limpio, y es un peaje barato:
está aislado, es mecánico y se testea solo. La alternativa —decorar las
entidades con `Mapped[...]`— haría que el dominio importe SQLAlchemy y ahí se
acabó la Clean Architecture.
"""

from __future__ import annotations

from viralforge.domain.identity.entities import Permission, RefreshToken, Role, User
from viralforge.domain.identity.value_objects import Email, PasswordHash, PermissionCode
from viralforge.infrastructure.db.models import (
    PermissionModel,
    RefreshTokenModel,
    RoleModel,
    UserModel,
)


def permission_to_domain(m: PermissionModel) -> Permission:
    return Permission(
        id=m.id,
        code=PermissionCode(m.code),
        description=m.description,
        created_at=m.created_at,
        updated_at=m.updated_at,
    )


def role_to_domain(m: RoleModel) -> Role:
    return Role(
        id=m.id,
        name=m.name,
        description=m.description,
        permissions={PermissionCode(p.code) for p in m.permissions},
        is_system=m.is_system,
        created_at=m.created_at,
        updated_at=m.updated_at,
        deleted_at=m.deleted_at,
    )


def user_to_domain(m: UserModel) -> User:
    return User(
        id=m.id,
        email=Email(m.email),
        password_hash=PasswordHash(m.password_hash) if m.password_hash else None,
        full_name=m.full_name,
        is_active=m.is_active,
        roles={role_to_domain(r) for r in m.roles if r.deleted_at is None},
        created_at=m.created_at,
        updated_at=m.updated_at,
        deleted_at=m.deleted_at,
    )


def refresh_token_to_domain(m: RefreshTokenModel) -> RefreshToken:
    return RefreshToken(
        id=m.id,
        user_id=m.user_id,
        token_hash=m.token_hash,
        family_id=m.family_id,
        expires_at=m.expires_at,
        revoked_at=m.revoked_at,
        replaced_by_id=m.replaced_by_id,
        created_at=m.created_at,
        updated_at=m.updated_at,
        deleted_at=m.deleted_at,
    )
