"""Inyección de dependencias de la API.

Aquí —y solo aquí— se atan puertos con adaptadores concretos. Es el único punto
donde `interfaces` conoce `infrastructure`; los casos de uso siguen sin saber que
Postgres existe (arquitectura.md §9).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from viralforge.application.common.ports import (
    ClockPort,
    PasswordHasherPort,
    TokenServicePort,
    UnitOfWork,
)
from viralforge.application.identity.use_cases import (
    AssignRoles,
    AuthenticateUser,
    CreateRole,
    DeactivateUser,
    GetUser,
    ListPermissions,
    ListRoles,
    ListUsers,
    RefreshTokens,
    RegisterUser,
    RevokeSession,
)
from viralforge.config import Settings, get_settings
from viralforge.domain.common.errors import AuthenticationError, PermissionDeniedError
from viralforge.domain.identity.entities import User
from viralforge.domain.identity.value_objects import PermissionCode
from viralforge.infrastructure.clock import SystemClock
from viralforge.infrastructure.db.unit_of_work import SqlAlchemyUnitOfWork
from viralforge.infrastructure.security import BcryptPasswordHasher, JwtTokenService

# auto_error=False: sin esto, FastAPI devuelve un 403 con su propio formato JSON
# cuando falta el header, saltándose nuestro handler RFC 7807. Preferimos
# levantar AuthenticationError y que salga por el mismo sitio que todo lo demás.
_bearer = HTTPBearer(auto_error=False)


# --------------------------------------------------------------- infraestructura


def get_app_settings() -> Settings:
    return get_settings()


SettingsDep = Annotated[Settings, Depends(get_app_settings)]


def get_uow(request: Request) -> UnitOfWork:
    # La session factory se construye una vez en el lifespan y vive en app.state.
    return SqlAlchemyUnitOfWork(request.app.state.session_factory)


def get_clock() -> ClockPort:
    return SystemClock()


def get_hasher(settings: SettingsDep) -> PasswordHasherPort:
    return BcryptPasswordHasher(rounds=settings.security.bcrypt_rounds)


def get_tokens(settings: SettingsDep) -> TokenServicePort:
    return JwtTokenService(settings.security)


UowDep = Annotated[UnitOfWork, Depends(get_uow)]
ClockDep = Annotated[ClockPort, Depends(get_clock)]
HasherDep = Annotated[PasswordHasherPort, Depends(get_hasher)]
TokensDep = Annotated[TokenServicePort, Depends(get_tokens)]


# ------------------------------------------------------------------ casos de uso


def get_authenticate_user(
    uow: UowDep, hasher: HasherDep, tokens: TokensDep, clock: ClockDep
) -> AuthenticateUser:
    return AuthenticateUser(uow=uow, hasher=hasher, tokens=tokens, clock=clock)


def get_refresh_tokens(uow: UowDep, tokens: TokensDep, clock: ClockDep) -> RefreshTokens:
    return RefreshTokens(uow=uow, tokens=tokens, clock=clock)


def get_revoke_session(uow: UowDep, tokens: TokensDep, clock: ClockDep) -> RevokeSession:
    return RevokeSession(uow=uow, tokens=tokens, clock=clock)


def get_register_user(uow: UowDep, hasher: HasherDep, clock: ClockDep) -> RegisterUser:
    return RegisterUser(uow=uow, hasher=hasher, clock=clock)


def get_list_users(uow: UowDep) -> ListUsers:
    return ListUsers(uow=uow)


def get_get_user(uow: UowDep) -> GetUser:
    return GetUser(uow=uow)


def get_assign_roles(uow: UowDep, clock: ClockDep) -> AssignRoles:
    return AssignRoles(uow=uow, clock=clock)


def get_deactivate_user(uow: UowDep, clock: ClockDep) -> DeactivateUser:
    return DeactivateUser(uow=uow, clock=clock)


def get_create_role(uow: UowDep, clock: ClockDep) -> CreateRole:
    return CreateRole(uow=uow, clock=clock)


def get_list_roles(uow: UowDep) -> ListRoles:
    return ListRoles(uow=uow)


def get_list_permissions(uow: UowDep) -> ListPermissions:
    return ListPermissions(uow=uow)


# ------------------------------------------------------------------ autenticación


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    tokens: TokensDep,
    uow: UowDep,
) -> User:
    """Valida el access token y devuelve el usuario **recargado de la base**.

    Se recarga a propósito, en vez de confiar en los `perms` del JWT: si a
    alguien le quitan un rol, el cambio surte efecto en el siguiente request y no
    dentro de 15 minutos. El coste es un SELECT por request; la alternativa es
    una ventana en la que un usuario degradado conserva sus permisos.

    Los claims del token siguen sirviendo para rechazar rápido lo evidente sin
    tocar la base de datos.
    """
    if credentials is None:
        raise AuthenticationError("Falta el header Authorization: Bearer")

    claims = tokens.decode_access_token(credentials.credentials)

    async with uow as u:
        user = await u.users.get(claims.subject)

    if user is None or not user.can_authenticate():
        raise AuthenticationError("La cuenta ya no puede autenticarse")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_permission(permission: PermissionCode) -> Callable[[User], User]:
    """Guardia de autorización para colgar de un endpoint.

    Uso:
        @router.get("/", dependencies=[Depends(require_permission(Permissions.USERS_READ))])

    La decisión la toma el dominio (`user.has_permission`), no este archivo. Aquí
    solo se traduce el "no" a un 403.
    """

    def guard(user: CurrentUser) -> User:
        if not user.has_permission(permission):
            raise PermissionDeniedError(f"Requiere el permiso {permission}")
        return user

    return guard
