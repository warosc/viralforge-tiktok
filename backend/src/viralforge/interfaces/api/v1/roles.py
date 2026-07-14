"""Router de roles y catálogo de permisos."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, status

from viralforge.application.identity.dto import CreateRoleCommand
from viralforge.application.identity.use_cases import CreateRole, ListPermissions, ListRoles
from viralforge.domain.identity.value_objects import Permissions
from viralforge.interfaces.api.deps import (
    get_create_role,
    get_list_permissions,
    get_list_roles,
    require_permission,
)
from viralforge.interfaces.api.v1.schemas import (
    CreateRoleRequest,
    ProblemResponse,
    RoleResponse,
)

router = APIRouter(tags=["roles"])

_FORBIDDEN: dict[int | str, dict[str, object]] = {
    401: {"model": ProblemResponse, "description": "No autenticado"},
    403: {"model": ProblemResponse, "description": "Permiso insuficiente"},
}


@router.get(
    "/roles",
    response_model=list[RoleResponse],
    summary="Listar roles",
    dependencies=[Depends(require_permission(Permissions.ROLES_READ))],
    responses=_FORBIDDEN,
)
async def list_roles(
    use_case: Annotated[ListRoles, Depends(get_list_roles)],
) -> list[RoleResponse]:
    return [RoleResponse.of(r) for r in await use_case.execute()]


@router.post(
    "/roles",
    response_model=RoleResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Crear rol",
    description="Solo admite permisos que existan en el catálogo.",
    dependencies=[Depends(require_permission(Permissions.ROLES_WRITE))],
    responses={**_FORBIDDEN, 409: {"model": ProblemResponse, "description": "Nombre duplicado"}},
)
async def create_role(
    body: CreateRoleRequest,
    use_case: Annotated[CreateRole, Depends(get_create_role)],
) -> RoleResponse:
    view = await use_case.execute(
        CreateRoleCommand(
            name=body.name,
            description=body.description,
            permission_codes=tuple(body.permission_codes),
        )
    )
    return RoleResponse.of(view)


@router.get(
    "/permissions",
    response_model=list[str],
    summary="Catálogo de permisos",
    description="Los códigos válidos para construir roles. Crece con cada fase.",
    dependencies=[Depends(require_permission(Permissions.ROLES_READ))],
    responses=_FORBIDDEN,
)
async def list_permissions(
    use_case: Annotated[ListPermissions, Depends(get_list_permissions)],
) -> list[str]:
    return list(await use_case.execute())
