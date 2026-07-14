"""Semilla de una instalación nueva.

Sin esto, una base de datos recién migrada no tiene ningún usuario y no hay forma
de entrar a crear el primero — el clásico problema del huevo y la gallina.

Es idempotente: corre en cada arranque y no hace nada si ya está sembrado.
"""

from __future__ import annotations

import structlog

from viralforge.application.common.ports import ClockPort, PasswordHasherPort, UnitOfWork
from viralforge.domain.identity.entities import Permission, Role, User
from viralforge.domain.identity.value_objects import (
    Email,
    PasswordHash,
    PermissionCode,
    Permissions,
)

_log = structlog.get_logger(__name__)

ADMIN_ROLE = "admin"

# El comodín tiene que existir como FILA en `permissions`, no solo como concepto:
# la relación rol↔permiso es una tabla de unión contra el catálogo, así que un
# permiso sin fila no se puede asociar a ningún rol. Sin esto el rol admin se crea
# con cero permisos y nadie puede hacer absolutamente nada — con un login que
# funciona, que es lo que lo vuelve difícil de diagnosticar.
#
# No se ofrece en el catálogo público (`ListPermissions` lo filtra) ni se puede
# conceder desde la API (`CreateRole` lo rechaza): es exclusivo de roles de sistema.
WILDCARD_DESCRIPTION = "Acceso total (reservado a roles de sistema)"


class BootstrapIdentity:
    def __init__(
        self,
        *,
        uow: UnitOfWork,
        hasher: PasswordHasherPort,
        clock: ClockPort,
    ) -> None:
        self._uow = uow
        self._hasher = hasher
        self._clock = clock

    async def execute(self, *, admin_email: str, admin_password: str) -> None:
        now = self._clock.now()

        async with self._uow as uow:
            # 1. Catálogo de permisos: se sincroniza siempre, porque cada fase
            #    nueva añade permisos y hay que darlos de alta al desplegar.
            #    El comodín va incluido: sin su fila, el rol admin no puede
            #    referenciarlo y queda sin permisos.
            for code in (PermissionCode.wildcard(), *Permissions.all()):
                if await uow.permissions.get_by_code(code) is None:
                    description = WILDCARD_DESCRIPTION if code.is_wildcard else str(code)
                    await uow.permissions.add(Permission(code=code, description=description))
                    _log.info("bootstrap.permission_created", code=str(code))

            # 2. Rol admin. Lleva el comodín para que las fases siguientes no
            #    tengan que acordarse de concederle sus permisos nuevos.
            admin_role = await uow.roles.get_by_name(ADMIN_ROLE)
            if admin_role is None:
                admin_role = Role(
                    name=ADMIN_ROLE,
                    description="Acceso total",
                    permissions=set(),
                    is_system=True,
                    created_at=now,
                    updated_at=now,
                )
                admin_role.grant(PermissionCode.wildcard(), at=now)
                await uow.roles.add(admin_role)
                _log.info("bootstrap.role_created", role=ADMIN_ROLE)

            # 3. Primer usuario.
            email = Email(admin_email)
            if await uow.users.exists_by_email(email):
                return

            user = User(
                email=email,
                password_hash=PasswordHash(self._hasher.hash(admin_password)),
                full_name="Administrador",
                created_at=now,
                updated_at=now,
            )
            user.assign_role(admin_role, at=now)
            await uow.users.add(user)
            _log.warning(
                "bootstrap.admin_created",
                email=str(email),
                hint="Cambia la contraseña del admin antes de exponer el servicio",
            )
