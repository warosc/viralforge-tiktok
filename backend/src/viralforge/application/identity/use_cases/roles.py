"""Casos de uso sobre roles y permisos."""

from __future__ import annotations

from viralforge.application.common.ports import ClockPort, UnitOfWork
from viralforge.application.identity.dto import CreateRoleCommand, RoleView
from viralforge.domain.common.errors import ConflictError, NotFoundError, PermissionDeniedError
from viralforge.domain.identity.entities import Role
from viralforge.domain.identity.value_objects import PermissionCode


class CreateRole:
    def __init__(self, *, uow: UnitOfWork, clock: ClockPort) -> None:
        self._uow = uow
        self._clock = clock

    async def execute(self, cmd: CreateRoleCommand) -> RoleView:
        now = self._clock.now()

        async with self._uow as uow:
            if await uow.roles.get_by_name(cmd.name) is not None:
                raise ConflictError(f"Ya existe un rol llamado {cmd.name!r}")

            codes: set[PermissionCode] = set()
            for raw in cmd.permission_codes:
                code = PermissionCode(raw)

                # El comodín SÍ existe como fila (el rol admin lo necesita), así
                # que la comprobación de catálogo de abajo lo dejaría pasar. Sin
                # esta guarda, cualquiera con `roles:write` podría crearse un rol
                # con `*` y auto-concedérselo: escalada a superadmin en dos
                # llamadas. El comodín es exclusivo del bootstrap.
                if code.is_wildcard:
                    raise PermissionDeniedError(
                        "El permiso '*' está reservado a los roles de sistema"
                    )

                # Un rol solo puede conceder permisos del catálogo. Sin esta
                # comprobación se pueden crear roles con permisos inventados que
                # no protegen nada y dan falsa sensación de seguridad.
                if await uow.permissions.get_by_code(code) is None:
                    raise NotFoundError(f"El permiso {raw!r} no está en el catálogo")
                codes.add(code)

            role = Role(
                name=cmd.name,
                description=cmd.description,
                permissions=codes,
                created_at=now,
                updated_at=now,
            )
            await uow.roles.add(role)
            return RoleView.of(role)


class ListRoles:
    def __init__(self, *, uow: UnitOfWork) -> None:
        self._uow = uow

    async def execute(self) -> tuple[RoleView, ...]:
        async with self._uow as uow:
            roles = await uow.roles.list()
            return tuple(sorted((RoleView.of(r) for r in roles), key=lambda r: r.name))


class ListPermissions:
    """El catálogo *concedible*.

    Excluye el comodín: existe como fila para que el rol admin lo referencie,
    pero ofrecerlo aquí sería anunciar un permiso que `CreateRole` rechaza.
    """

    def __init__(self, *, uow: UnitOfWork) -> None:
        self._uow = uow

    async def execute(self) -> tuple[str, ...]:
        async with self._uow as uow:
            perms = await uow.permissions.list()
            return tuple(sorted(str(p.code) for p in perms if not p.code.is_wildcard))
