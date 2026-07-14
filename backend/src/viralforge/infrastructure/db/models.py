"""Modelos SQLAlchemy del contexto Identity.

Son estructuras de persistencia, NO entidades de dominio. La traducción está en
`mappers.py`. Mantenerlos separados es lo que permite que el esquema evolucione
(índices, desnormalizaciones, particiones) sin arrastrar al dominio.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, Column, ForeignKey, Index, String, Table
from sqlalchemy.orm import Mapped, mapped_column, relationship

from viralforge.infrastructure.db.base import Audit, Base, SoftDelete, Timestamps, UUIDPk

# Tablas de unión. Sin modelo propio: no tienen identidad ni comportamiento,
# solo relacionan. Un modelo aquí sería ceremonia sin beneficio.
user_roles = Table(
    "user_roles",
    Base.metadata,
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("role_id", ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True),
    # La fase 3 añade aquí `project_id` (nullable = rol global) cuando exista
    # la tabla projects. Ver arquitectura.md §15, observación 1.
)

role_permissions = Table(
    "role_permissions",
    Base.metadata,
    Column("role_id", ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True),
    Column("permission_id", ForeignKey("permissions.id", ondelete="CASCADE"), primary_key=True),
)


class PermissionModel(UUIDPk, Timestamps, Base):
    __tablename__ = "permissions"

    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    description: Mapped[str] = mapped_column(String(255), default="", nullable=False)


class RoleModel(UUIDPk, Timestamps, SoftDelete, Audit, Base):
    __tablename__ = "roles"

    name: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    is_system: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    permissions: Mapped[list[PermissionModel]] = relationship(
        secondary=role_permissions,
        lazy="selectin",  # sin esto, cada rol dispara su propio SELECT (N+1)
    )

    __table_args__ = (
        # Único entre los vivos. Un rol borrado no debe bloquear el nombre para
        # siempre; un UNIQUE normal haría justo eso.
        Index(
            "uq_roles_name_alive",
            "name",
            unique=True,
            postgresql_where=Column("deleted_at").is_(None),
            sqlite_where=Column("deleted_at").is_(None),
        ),
    )


class UserModel(UUIDPk, Timestamps, SoftDelete, Audit, Base):
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(320), nullable=False)
    password_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    full_name: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    roles: Mapped[list[RoleModel]] = relationship(secondary=user_roles, lazy="selectin")

    __table_args__ = (
        Index(
            "uq_users_email_alive",
            "email",
            unique=True,
            postgresql_where=Column("deleted_at").is_(None),
            sqlite_where=Column("deleted_at").is_(None),
        ),
    )


class RefreshTokenModel(UUIDPk, Timestamps, SoftDelete, Base):
    __tablename__ = "refresh_tokens"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    # SHA-256 en hex = 64 chars. Único: dos tokens con el mismo hash sería una
    # colisión que no puede pasar, y si pasa queremos enterarnos con un error.
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    family_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    expires_at: Mapped[datetime] = mapped_column(nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(nullable=True)
    replaced_by_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)

    __table_args__ = (
        # Revocar una familia entera es la operación crítica de la detección de
        # reuso: tiene que ser un index scan, no un seq scan.
        Index("ix_refresh_tokens_family_id", "family_id"),
        Index("ix_refresh_tokens_user_id", "user_id"),
        # Para el job de limpieza de tokens caducados.
        Index("ix_refresh_tokens_expires_at", "expires_at"),
    )
