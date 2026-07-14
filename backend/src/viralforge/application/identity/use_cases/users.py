"""Casos de uso sobre usuarios."""

from __future__ import annotations

import uuid

from viralforge.application.common.ports import ClockPort, PasswordHasherPort, UnitOfWork
from viralforge.application.identity.dto import (
    AssignRolesCommand,
    PageView,
    RegisterUserCommand,
    UserView,
)
from viralforge.domain.common.errors import ConflictError, NotFoundError, ValidationError
from viralforge.domain.identity.entities import User
from viralforge.domain.identity.value_objects import Email, PasswordHash

MIN_PASSWORD_LENGTH = 10


def _validate_password(plain: str) -> None:
    """Política de contraseñas.

    Vive en la aplicación y no en el dominio porque el dominio nunca ve la
    contraseña en claro, solo su hash — es una regla sobre un dato que el
    dominio, por diseño, no conoce.
    """
    if len(plain) < MIN_PASSWORD_LENGTH:
        raise ValidationError(f"La contraseña debe tener al menos {MIN_PASSWORD_LENGTH} caracteres")
    if plain.isdigit() or plain.isalpha():
        raise ValidationError("La contraseña debe combinar letras y números")


class RegisterUser:
    def __init__(self, *, uow: UnitOfWork, hasher: PasswordHasherPort, clock: ClockPort) -> None:
        self._uow = uow
        self._hasher = hasher
        self._clock = clock

    async def execute(self, cmd: RegisterUserCommand) -> UserView:
        _validate_password(cmd.password)
        email = Email(cmd.email)
        now = self._clock.now()

        async with self._uow as uow:
            if await uow.users.exists_by_email(email):
                raise ConflictError(f"Ya existe un usuario con el email {email}")

            user = User(
                email=email,
                password_hash=PasswordHash(self._hasher.hash(cmd.password)),
                full_name=cmd.full_name.strip(),
                created_at=now,
                updated_at=now,
            )

            for name in cmd.role_names:
                role = await uow.roles.get_by_name(name)
                if role is None:
                    raise NotFoundError(f"El rol {name!r} no existe")
                user.assign_role(role, at=now)

            await uow.users.add(user)
            view = UserView.of(user)

        return view


class ListUsers:
    def __init__(self, *, uow: UnitOfWork) -> None:
        self._uow = uow

    async def execute(self, *, limit: int = 50, offset: int = 0) -> PageView:
        async with self._uow as uow:
            users = await uow.users.list(limit=limit, offset=offset)
            total = await uow.users.count()
            return PageView(
                items=tuple(UserView.of(u) for u in users),
                total=total,
                limit=limit,
                offset=offset,
            )


class GetUser:
    def __init__(self, *, uow: UnitOfWork) -> None:
        self._uow = uow

    async def execute(self, user_id: uuid.UUID) -> UserView:
        async with self._uow as uow:
            user = await uow.users.get(user_id)
            if user is None or user.is_deleted:
                raise NotFoundError(f"No existe el usuario {user_id}")
            return UserView.of(user)


class AssignRoles:
    """Reemplaza el juego de roles del usuario. No es incremental: el cliente
    manda el estado deseado y el servidor lo hace realidad."""

    def __init__(self, *, uow: UnitOfWork, clock: ClockPort) -> None:
        self._uow = uow
        self._clock = clock

    async def execute(self, cmd: AssignRolesCommand) -> UserView:
        now = self._clock.now()

        async with self._uow as uow:
            user = await uow.users.get(cmd.user_id)
            if user is None or user.is_deleted:
                raise NotFoundError(f"No existe el usuario {cmd.user_id}")

            resolved = []
            for name in cmd.role_names:
                role = await uow.roles.get_by_name(name)
                if role is None:
                    raise NotFoundError(f"El rol {name!r} no existe")
                resolved.append(role)

            for role in list(user.roles):
                user.unassign_role(role, at=now)
            for role in resolved:
                user.assign_role(role, at=now)

            await uow.users.update(user)
            return UserView.of(user)


class DeactivateUser:
    def __init__(self, *, uow: UnitOfWork, clock: ClockPort) -> None:
        self._uow = uow
        self._clock = clock

    async def execute(self, user_id: uuid.UUID, *, actor_id: uuid.UUID) -> UserView:
        if user_id == actor_id:
            # Sin esta guarda, el único admin puede dejarse fuera de su propia
            # instalación y no hay forma de volver a entrar.
            raise ConflictError("No puedes desactivar tu propia cuenta")

        now = self._clock.now()
        async with self._uow as uow:
            user = await uow.users.get(user_id)
            if user is None or user.is_deleted:
                raise NotFoundError(f"No existe el usuario {user_id}")

            user.deactivate(at=now)
            await uow.users.update(user)
            # Desactivar sin revocar dejaría al usuario dentro hasta que expire su
            # access token. Los refresh tokens mueren aquí mismo.
            await uow.refresh_tokens.revoke_all_for_user(user_id, at=now)
            return UserView.of(user)
