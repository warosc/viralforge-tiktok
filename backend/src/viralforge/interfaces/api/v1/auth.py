"""Router de autenticación.

Los endpoints son traductores: parsean, llaman un caso de uso, serializan. Cero
lógica de negocio, cero try/except (los errores salen por el handler global).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, status

from viralforge.application.identity.dto import AuthenticateCommand, RefreshCommand, UserView
from viralforge.application.identity.use_cases import (
    AuthenticateUser,
    RefreshTokens,
    RevokeSession,
)
from viralforge.interfaces.api.deps import (
    CurrentUser,
    get_authenticate_user,
    get_refresh_tokens,
    get_revoke_session,
)
from viralforge.interfaces.api.v1.schemas import (
    LoginRequest,
    ProblemResponse,
    RefreshRequest,
    TokenPairResponse,
    UserResponse,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/login",
    response_model=TokenPairResponse,
    summary="Iniciar sesión",
    responses={401: {"model": ProblemResponse, "description": "Credenciales inválidas"}},
)
async def login(
    body: LoginRequest,
    use_case: Annotated[AuthenticateUser, Depends(get_authenticate_user)],
) -> TokenPairResponse:
    view = await use_case.execute(AuthenticateCommand(email=body.email, password=body.password))
    return TokenPairResponse.of(view)


@router.post(
    "/refresh",
    response_model=TokenPairResponse,
    summary="Rotar el par de tokens",
    description=(
        "Canjea un refresh token por uno nuevo. **El token entregado queda "
        "invalidado**: cada refresh vale un solo uso. Reusar uno ya canjeado "
        "revoca toda la familia de sesiones por sospecha de robo."
    ),
    responses={401: {"model": ProblemResponse, "description": "Token inválido o expirado"}},
)
async def refresh(
    body: RefreshRequest,
    use_case: Annotated[RefreshTokens, Depends(get_refresh_tokens)],
) -> TokenPairResponse:
    view = await use_case.execute(RefreshCommand(refresh_token=body.refresh_token))
    return TokenPairResponse.of(view)


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Cerrar sesión",
    description="Idempotente: cerrar una sesión ya cerrada devuelve 204 igual.",
)
async def logout(
    body: RefreshRequest,
    use_case: Annotated[RevokeSession, Depends(get_revoke_session)],
) -> None:
    await use_case.execute(RefreshCommand(refresh_token=body.refresh_token))


@router.get(
    "/me",
    response_model=UserResponse,
    summary="Usuario autenticado",
    responses={401: {"model": ProblemResponse, "description": "No autenticado"}},
)
async def me(user: CurrentUser) -> UserResponse:
    return UserResponse.of(UserView.of(user))
