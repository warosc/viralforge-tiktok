"""Implementaciones SQLAlchemy de los puertos de repositorio.

Única capa con `import sqlalchemy`. Todo lo que sale de aquí son entidades de
dominio; todo lo que entra, también.
"""

from __future__ import annotations

import builtins
import uuid
from datetime import datetime
from typing import Any, cast

from sqlalchemy import CursorResult, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from viralforge.domain.common.errors import NotFoundError
from viralforge.domain.identity.entities import Permission, RefreshToken, Role, User
from viralforge.domain.identity.repositories import (
    PermissionRepository,
    RefreshTokenRepository,
    RoleRepository,
    UserRepository,
)
from viralforge.domain.identity.value_objects import Email, PermissionCode
from viralforge.infrastructure.db.mappers import (
    permission_to_domain,
    refresh_token_to_domain,
    role_to_domain,
    user_to_domain,
)
from viralforge.infrastructure.db.models import (
    PermissionModel,
    RefreshTokenModel,
    RoleModel,
    UserModel,
)


class SqlAlchemyUserRepository(UserRepository):
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def get(self, user_id: uuid.UUID) -> User | None:
        m = await self._s.get(UserModel, user_id)
        return user_to_domain(m) if m else None

    async def get_by_email(self, email: Email) -> User | None:
        stmt = select(UserModel).where(
            UserModel.email == str(email), UserModel.deleted_at.is_(None)
        )
        m = (await self._s.execute(stmt)).scalar_one_or_none()
        return user_to_domain(m) if m else None

    async def exists_by_email(self, email: Email) -> bool:
        stmt = (
            select(func.count())
            .select_from(UserModel)
            .where(UserModel.email == str(email), UserModel.deleted_at.is_(None))
        )
        return bool((await self._s.execute(stmt)).scalar_one())

    async def add(self, user: User) -> None:
        m = UserModel(
            id=user.id,
            email=str(user.email),
            password_hash=user.password_hash.value if user.password_hash else None,
            full_name=user.full_name,
            is_active=user.is_active,
            created_at=user.created_at,
            updated_at=user.updated_at,
            deleted_at=user.deleted_at,
        )
        m.roles = await self._resolve_roles(user)
        self._s.add(m)
        await self._s.flush()

    async def update(self, user: User) -> None:
        m = await self._s.get(UserModel, user.id)
        if m is None:
            raise NotFoundError(f"No existe el usuario {user.id}")

        m.email = str(user.email)
        m.password_hash = user.password_hash.value if user.password_hash else None
        m.full_name = user.full_name
        m.is_active = user.is_active
        m.updated_at = user.updated_at
        m.deleted_at = user.deleted_at
        m.roles = await self._resolve_roles(user)
        await self._s.flush()

    # `builtins.list` y no `list`: el método `list` de esta clase sombrea al
    # builtin dentro del ámbito de la clase, así que la anotación se resolvería
    # al método. Es un error de tipos, no de runtime — pero mypy sí lo ve.
    async def list(
        self, *, limit: int = 50, offset: int = 0, include_deleted: bool = False
    ) -> builtins.list[User]:
        stmt = select(UserModel).order_by(UserModel.created_at.desc()).limit(limit).offset(offset)
        if not include_deleted:
            stmt = stmt.where(UserModel.deleted_at.is_(None))
        rows = (await self._s.execute(stmt)).scalars().all()
        return [user_to_domain(m) for m in rows]

    async def count(self, *, include_deleted: bool = False) -> int:
        stmt = select(func.count()).select_from(UserModel)
        if not include_deleted:
            stmt = stmt.where(UserModel.deleted_at.is_(None))
        return int((await self._s.execute(stmt)).scalar_one())

    async def _resolve_roles(self, user: User) -> builtins.list[RoleModel]:
        """Los roles ya existen; aquí solo se ata la relación.

        Se recargan por ID en vez de reusar los objetos del dominio porque
        SQLAlchemy necesita instancias vivas de ESTA sesión: meter un objeto de
        otra sesión (o construido a mano) provoca un INSERT duplicado.
        """
        if not user.roles:
            return []
        ids = [r.id for r in user.roles]
        stmt = select(RoleModel).where(RoleModel.id.in_(ids))
        return list((await self._s.execute(stmt)).scalars().all())


class SqlAlchemyRoleRepository(RoleRepository):
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def get(self, role_id: uuid.UUID) -> Role | None:
        m = await self._s.get(RoleModel, role_id)
        return role_to_domain(m) if m else None

    async def get_by_name(self, name: str) -> Role | None:
        stmt = select(RoleModel).where(RoleModel.name == name, RoleModel.deleted_at.is_(None))
        m = (await self._s.execute(stmt)).scalar_one_or_none()
        return role_to_domain(m) if m else None

    async def add(self, role: Role) -> None:
        m = RoleModel(
            id=role.id,
            name=role.name,
            description=role.description,
            is_system=role.is_system,
            created_at=role.created_at,
            updated_at=role.updated_at,
            deleted_at=role.deleted_at,
        )
        m.permissions = await self._resolve_permissions(role)
        self._s.add(m)
        await self._s.flush()

    async def update(self, role: Role) -> None:
        m = await self._s.get(RoleModel, role.id)
        if m is None:
            raise NotFoundError(f"No existe el rol {role.id}")
        m.name = role.name
        m.description = role.description
        m.is_system = role.is_system
        m.updated_at = role.updated_at
        m.deleted_at = role.deleted_at
        m.permissions = await self._resolve_permissions(role)
        await self._s.flush()

    async def list(self, *, include_deleted: bool = False) -> builtins.list[Role]:
        stmt = select(RoleModel).order_by(RoleModel.name)
        if not include_deleted:
            stmt = stmt.where(RoleModel.deleted_at.is_(None))
        rows = (await self._s.execute(stmt)).scalars().all()
        return [role_to_domain(m) for m in rows]

    async def _resolve_permissions(self, role: Role) -> builtins.list[PermissionModel]:
        if not role.permissions:
            return []
        codes = [str(p) for p in role.permissions]
        stmt = select(PermissionModel).where(PermissionModel.code.in_(codes))
        return list((await self._s.execute(stmt)).scalars().all())


class SqlAlchemyPermissionRepository(PermissionRepository):
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def get_by_code(self, code: PermissionCode) -> Permission | None:
        stmt = select(PermissionModel).where(PermissionModel.code == str(code))
        m = (await self._s.execute(stmt)).scalar_one_or_none()
        return permission_to_domain(m) if m else None

    async def add(self, permission: Permission) -> None:
        self._s.add(
            PermissionModel(
                id=permission.id,
                code=str(permission.code),
                description=permission.description,
                created_at=permission.created_at,
                updated_at=permission.updated_at,
            )
        )
        await self._s.flush()

    async def list(self) -> builtins.list[Permission]:
        stmt = select(PermissionModel).order_by(PermissionModel.code)
        rows = (await self._s.execute(stmt)).scalars().all()
        return [permission_to_domain(m) for m in rows]


class SqlAlchemyRefreshTokenRepository(RefreshTokenRepository):
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def get_by_hash(self, token_hash: str) -> RefreshToken | None:
        stmt = select(RefreshTokenModel).where(RefreshTokenModel.token_hash == token_hash)
        m = (await self._s.execute(stmt)).scalar_one_or_none()
        return refresh_token_to_domain(m) if m else None

    async def add(self, token: RefreshToken) -> None:
        self._s.add(
            RefreshTokenModel(
                id=token.id,
                user_id=token.user_id,
                token_hash=token.token_hash,
                family_id=token.family_id,
                expires_at=token.expires_at,
                revoked_at=token.revoked_at,
                replaced_by_id=token.replaced_by_id,
                created_at=token.created_at,
                updated_at=token.updated_at,
            )
        )
        await self._s.flush()

    async def update(self, token: RefreshToken) -> None:
        m = await self._s.get(RefreshTokenModel, token.id)
        if m is None:
            raise NotFoundError(f"No existe el refresh token {token.id}")
        m.revoked_at = token.revoked_at
        m.replaced_by_id = token.replaced_by_id
        m.updated_at = token.updated_at
        await self._s.flush()

    async def revoke_family(self, family_id: uuid.UUID, *, at: datetime) -> int:
        """UPDATE en bloque, a propósito.

        Cargar la familia y revocarla una por una abriría una ventana en la que
        el atacante sigue rotando tokens. Aquí se cierra de golpe.
        """
        stmt = (
            update(RefreshTokenModel)
            .where(
                RefreshTokenModel.family_id == family_id,
                RefreshTokenModel.revoked_at.is_(None),
            )
            .values(revoked_at=at, updated_at=at)
        )
        # `execute()` está tipado como Result, pero un UPDATE devuelve siempre un
        # CursorResult, que es el único que expone rowcount.
        result = cast("CursorResult[Any]", await self._s.execute(stmt))
        return int(result.rowcount or 0)

    async def revoke_all_for_user(self, user_id: uuid.UUID, *, at: datetime) -> int:
        stmt = (
            update(RefreshTokenModel)
            .where(
                RefreshTokenModel.user_id == user_id,
                RefreshTokenModel.revoked_at.is_(None),
            )
            .values(revoked_at=at, updated_at=at)
        )
        result = cast("CursorResult[Any]", await self._s.execute(stmt))
        return int(result.rowcount or 0)
