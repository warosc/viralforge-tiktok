"""Unit of Work sobre una AsyncSession."""

from __future__ import annotations

from types import TracebackType
from typing import Self

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from viralforge.application.common.ports import UnitOfWork
from viralforge.infrastructure.db.repositories import (
    SqlAlchemyPermissionRepository,
    SqlAlchemyRefreshTokenRepository,
    SqlAlchemyRoleRepository,
    SqlAlchemyUserRepository,
)


class SqlAlchemyUnitOfWork(UnitOfWork):
    """Commit al salir limpio, rollback si hubo excepción.

    Ningún caso de uso llama `commit()` a mano: el `async with` ya lo hace. Así
    no existe el bug de "se me olvidó commitear" ni el de "commiteé a medias".
    """

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._factory = session_factory
        self._session: AsyncSession | None = None
        self._depth = 0

    async def __aenter__(self) -> Self:
        # Reentrante: un caso de uso puede llamar a otro sin abrir una segunda
        # transacción. Solo el `with` más externo commitea.
        if self._depth == 0:
            self._session = self._factory()
            self._bind_repositories(self._session)
        self._depth += 1
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._depth -= 1
        if self._depth > 0:
            return

        assert self._session is not None
        try:
            if exc_type is None:
                await self._session.commit()
            else:
                await self._session.rollback()
        finally:
            await self._session.close()
            self._session = None

    async def commit(self) -> None:
        if self._session is not None:
            await self._session.commit()

    async def rollback(self) -> None:
        if self._session is not None:
            await self._session.rollback()

    def _bind_repositories(self, session: AsyncSession) -> None:
        self.users = SqlAlchemyUserRepository(session)
        self.roles = SqlAlchemyRoleRepository(session)
        self.permissions = SqlAlchemyPermissionRepository(session)
        self.refresh_tokens = SqlAlchemyRefreshTokenRepository(session)
