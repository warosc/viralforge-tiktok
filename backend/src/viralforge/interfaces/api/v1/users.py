"""Router de usuarios."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from viralforge.application.identity.dto import AssignRolesCommand, RegisterUserCommand
from viralforge.application.identity.use_cases import (
    AssignRoles,
    DeactivateUser,
    GetUser,
    ListUsers,
    RegisterUser,
)
from viralforge.domain.identity.value_objects import Permissions
from viralforge.interfaces.api.deps import (
    CurrentUser,
    get_assign_roles,
    get_deactivate_user,
    get_get_user,
    get_list_users,
    get_register_user,
    require_permission,
)
from viralforge.interfaces.api.v1.schemas import (
    AssignRolesRequest,
    ProblemResponse,
    RegisterUserRequest,
    UserPageResponse,
    UserResponse,
)

router = APIRouter(prefix="/users", tags=["users"])

_FORBIDDEN: dict[int | str, dict[str, object]] = {
    401: {"model": ProblemResponse, "description": "No autenticado"},
    403: {"model": ProblemResponse, "description": "Permiso insuficiente"},
}


@router.get(
    "",
    response_model=UserPageResponse,
    summary="Listar usuarios",
    dependencies=[Depends(require_permission(Permissions.USERS_READ))],
    responses=_FORBIDDEN,
)
async def list_users(
    use_case: Annotated[ListUsers, Depends(get_list_users)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> UserPageResponse:
    return UserPageResponse.of(await use_case.execute(limit=limit, offset=offset))


@router.post(
    "",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Crear usuario",
    dependencies=[Depends(require_permission(Permissions.USERS_WRITE))],
    responses={**_FORBIDDEN, 409: {"model": ProblemResponse, "description": "Email ya registrado"}},
)
async def register_user(
    body: RegisterUserRequest,
    use_case: Annotated[RegisterUser, Depends(get_register_user)],
) -> UserResponse:
    view = await use_case.execute(
        RegisterUserCommand(
            email=body.email,
            password=body.password,
            full_name=body.full_name,
            role_names=tuple(body.role_names),
        )
    )
    return UserResponse.of(view)


@router.get(
    "/{user_id}",
    response_model=UserResponse,
    summary="Obtener usuario",
    dependencies=[Depends(require_permission(Permissions.USERS_READ))],
    responses={**_FORBIDDEN, 404: {"model": ProblemResponse, "description": "No existe"}},
)
async def get_user(
    user_id: uuid.UUID,
    use_case: Annotated[GetUser, Depends(get_get_user)],
) -> UserResponse:
    return UserResponse.of(await use_case.execute(user_id))


@router.put(
    "/{user_id}/roles",
    response_model=UserResponse,
    summary="Reemplazar los roles de un usuario",
    description="PUT y no PATCH: se manda el juego completo de roles, no un delta.",
    dependencies=[Depends(require_permission(Permissions.USERS_WRITE))],
    responses={**_FORBIDDEN, 404: {"model": ProblemResponse, "description": "No existe"}},
)
async def assign_roles(
    user_id: uuid.UUID,
    body: AssignRolesRequest,
    use_case: Annotated[AssignRoles, Depends(get_assign_roles)],
) -> UserResponse:
    view = await use_case.execute(
        AssignRolesCommand(user_id=user_id, role_names=tuple(body.role_names))
    )
    return UserResponse.of(view)


@router.post(
    "/{user_id}/deactivate",
    response_model=UserResponse,
    summary="Desactivar usuario",
    description="Revoca además todas sus sesiones. No puedes desactivarte a ti mismo.",
    dependencies=[Depends(require_permission(Permissions.USERS_WRITE))],
    responses={**_FORBIDDEN, 409: {"model": ProblemResponse, "description": "Auto-desactivación"}},
)
async def deactivate_user(
    user_id: uuid.UUID,
    actor: CurrentUser,
    use_case: Annotated[DeactivateUser, Depends(get_deactivate_user)],
) -> UserResponse:
    return UserResponse.of(await use_case.execute(user_id, actor_id=actor.id))
