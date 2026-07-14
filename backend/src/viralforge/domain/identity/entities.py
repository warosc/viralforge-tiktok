"""Entidades del contexto Identity."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from viralforge.domain.common.entity import AggregateRoot, new_id
from viralforge.domain.common.errors import ConflictError, ValidationError
from viralforge.domain.identity.value_objects import Email, PasswordHash, PermissionCode


@dataclass(eq=False)
class Permission(AggregateRoot):
    """Un permiso del catálogo. Datos de referencia: se siembran, no se editan."""

    code: PermissionCode = field(default_factory=PermissionCode.wildcard)
    description: str = ""


@dataclass(eq=False)
class Role(AggregateRoot):
    """Un rol agrupa permisos.

    Es raíz de agregado para su propio CRUD, y a la vez viaja dentro de `User`
    como dato de referencia. No hay contradicción: las transacciones no se
    solapan — asignar un rol a un usuario escribe en el agregado User (la fila de
    unión), y editar los permisos de un rol escribe en el agregado Role.
    """

    name: str = ""
    description: str = ""
    permissions: set[PermissionCode] = field(default_factory=set)
    is_system: bool = False
    """Los roles de sistema (admin) no se pueden borrar: dejarían la instalación sin acceso."""

    def __post_init__(self) -> None:
        if not self.name or not self.name.strip():
            raise ValidationError("El rol necesita un nombre")
        self.name = self.name.strip()

    def grant(self, permission: PermissionCode, *, at: datetime) -> None:
        if permission not in self.permissions:
            self.permissions.add(permission)
            self.touch(at=at)

    def revoke(self, permission: PermissionCode, *, at: datetime) -> None:
        if permission in self.permissions:
            self.permissions.discard(permission)
            self.touch(at=at)

    def replace_permissions(self, permissions: set[PermissionCode], *, at: datetime) -> None:
        if permissions != self.permissions:
            self.permissions = set(permissions)
            self.touch(at=at)

    def grants(self, permission: PermissionCode) -> bool:
        return any(p.is_wildcard for p in self.permissions) or permission in self.permissions

    def soft_delete(self, *, at: datetime) -> None:
        if self.is_system:
            raise ConflictError(f"El rol de sistema {self.name!r} no se puede borrar")
        super().soft_delete(at=at)


@dataclass(eq=False)
class User(AggregateRoot):
    """El usuario y sus roles.

    `roles` viene cargado por el repositorio. Es lo que permite que
    `has_permission` sea una pregunta al dominio y no un JOIN esparcido por los
    endpoints.
    """

    email: Email = field(default_factory=lambda: Email("placeholder@example.com"))
    password_hash: PasswordHash | None = None
    full_name: str = ""
    is_active: bool = True
    roles: set[Role] = field(default_factory=set)

    # ---------------------------------------------------------------- estado

    def activate(self, *, at: datetime) -> None:
        if not self.is_active:
            self.is_active = True
            self.touch(at=at)

    def deactivate(self, *, at: datetime) -> None:
        if self.is_active:
            self.is_active = False
            self.touch(at=at)

    def change_password(self, password_hash: PasswordHash, *, at: datetime) -> None:
        self.password_hash = password_hash
        self.touch(at=at)

    def rename(self, full_name: str, *, at: datetime) -> None:
        name = full_name.strip()
        if not name:
            raise ValidationError("El nombre no puede quedar vacío")
        if name != self.full_name:
            self.full_name = name
            self.touch(at=at)

    # ---------------------------------------------------------------- roles

    def assign_role(self, role: Role, *, at: datetime) -> None:
        if role not in self.roles:
            self.roles.add(role)
            self.touch(at=at)

    def unassign_role(self, role: Role, *, at: datetime) -> None:
        if role in self.roles:
            self.roles.discard(role)
            self.touch(at=at)

    # ---------------------------------------------------------------- authz

    @property
    def permissions(self) -> set[PermissionCode]:
        return {p for role in self.roles for p in role.permissions}

    @property
    def is_superadmin(self) -> bool:
        return any(p.is_wildcard for p in self.permissions)

    def has_permission(self, permission: PermissionCode) -> bool:
        """Un usuario inactivo no tiene ningún permiso, tenga los roles que tenga.

        Poner esta regla aquí y no en el middleware es lo que garantiza que
        desactivar a alguien lo desactive de verdad, en todos los caminos.
        """
        if not self.is_active or self.is_deleted:
            return False
        return any(role.grants(permission) for role in self.roles)

    def can_authenticate(self) -> bool:
        return self.is_active and not self.is_deleted and self.password_hash is not None


@dataclass(eq=False)
class RefreshToken(AggregateRoot):
    """Refresh token con rotación y detección de reuso.

    Guardamos solo el hash: una filtración de la base de datos no debe entregar
    sesiones vivas.

    `family_id` agrupa todos los tokens descendientes de un login. Si alguien
    presenta un token ya rotado, o fue un robo o fue un cliente con un bug; en
    ambos casos la respuesta correcta es matar la familia entera y forzar login.
    """

    user_id: uuid.UUID = field(default_factory=new_id)
    token_hash: str = ""
    family_id: uuid.UUID = field(default_factory=new_id)
    expires_at: datetime = field(default_factory=lambda: datetime.min)
    revoked_at: datetime | None = None
    replaced_by_id: uuid.UUID | None = None

    @classmethod
    def issue(
        cls,
        *,
        user_id: uuid.UUID,
        token_hash: str,
        ttl: timedelta,
        at: datetime,
        family_id: uuid.UUID | None = None,
    ) -> RefreshToken:
        return cls(
            user_id=user_id,
            token_hash=token_hash,
            family_id=family_id or new_id(),
            expires_at=at + ttl,
            created_at=at,
            updated_at=at,
        )

    @property
    def is_revoked(self) -> bool:
        return self.revoked_at is not None

    def is_expired(self, *, at: datetime) -> bool:
        return at >= self.expires_at

    def is_usable(self, *, at: datetime) -> bool:
        return not self.is_revoked and not self.is_expired(at=at) and not self.is_deleted

    def revoke(self, *, at: datetime, replaced_by_id: uuid.UUID | None = None) -> None:
        if self.is_revoked:
            return
        self.revoked_at = at
        self.replaced_by_id = replaced_by_id
        self.touch(at=at)
