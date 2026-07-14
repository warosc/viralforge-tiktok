"""Rotación de refresh tokens, con detección de reuso."""

from __future__ import annotations

import structlog

from viralforge.application.common.ports import ClockPort, TokenServicePort, UnitOfWork
from viralforge.application.identity.dto import RefreshCommand, TokenPairView
from viralforge.domain.common.errors import AuthenticationError
from viralforge.domain.identity.entities import RefreshToken

_log = structlog.get_logger(__name__)


class RefreshTokens:
    """Un refresh token vale exactamente un uso.

    Al canjearlo se revoca y se emite uno nuevo de la misma familia. Si alguien
    presenta un token **ya revocado**, hay dos explicaciones: se lo robaron y el
    ladrón lo está reusando, o un cliente con un bug reintentó. No podemos
    distinguirlas, así que asumimos lo peor y matamos la familia entera. El coste
    del falso positivo es un login; el del falso negativo, una cuenta tomada.
    """

    def __init__(
        self,
        *,
        uow: UnitOfWork,
        tokens: TokenServicePort,
        clock: ClockPort,
    ) -> None:
        self._uow = uow
        self._tokens = tokens
        self._clock = clock

    async def execute(self, cmd: RefreshCommand) -> TokenPairView:
        now = self._clock.now()
        token_hash = self._tokens.hash_refresh_token(cmd.refresh_token)

        async with self._uow as uow:
            stored = await uow.refresh_tokens.get_by_hash(token_hash)
            if stored is None:
                raise AuthenticationError("Refresh token inválido")

            if stored.is_revoked:
                killed = await uow.refresh_tokens.revoke_family(stored.family_id, at=now)
                # Commit explícito ANTES del raise. El `async with` hace rollback
                # cuando sale por excepción, así que sin esto la revocación se
                # desharía sola: quedaría el log de "reuso detectado" y la familia
                # entera seguiría viva. La defensa se anularía a sí misma.
                await uow.commit()
                _log.warning(
                    "refresh_token.reuse_detected",
                    user_id=str(stored.user_id),
                    family_id=str(stored.family_id),
                    revoked_tokens=killed,
                )
                raise AuthenticationError("Refresh token inválido")

            if not stored.is_usable(at=now):
                raise AuthenticationError("Refresh token expirado")

            user = await uow.users.get(stored.user_id)
            if user is None or not user.can_authenticate():
                # La cuenta se desactivó después de emitir el token: no basta con
                # negar el refresh, hay que tumbar las sesiones vivas.
                await uow.refresh_tokens.revoke_all_for_user(stored.user_id, at=now)
                await uow.commit()  # mismo motivo: el raise de abajo haría rollback
                raise AuthenticationError("La cuenta ya no puede autenticarse")

            rotated = RefreshToken.issue(
                user_id=user.id,
                token_hash="",  # se rellena abajo, tras generar el secreto
                ttl=self._tokens.refresh_ttl,
                at=now,
                family_id=stored.family_id,
            )
            raw_refresh = self._tokens.generate_refresh_token()
            rotated.token_hash = self._tokens.hash_refresh_token(raw_refresh)

            stored.revoke(at=now, replaced_by_id=rotated.id)
            await uow.refresh_tokens.update(stored)
            await uow.refresh_tokens.add(rotated)

            access, expires_at = self._tokens.issue_access_token(
                user_id=user.id,
                permissions=tuple(sorted(str(p) for p in user.permissions)),
                now=now,
            )

        return TokenPairView(access_token=access, refresh_token=raw_refresh, expires_at=expires_at)


class RevokeSession:
    """Logout. Idempotente a propósito: cerrar sesión dos veces no es un error."""

    def __init__(self, *, uow: UnitOfWork, tokens: TokenServicePort, clock: ClockPort) -> None:
        self._uow = uow
        self._tokens = tokens
        self._clock = clock

    async def execute(self, cmd: RefreshCommand) -> None:
        now = self._clock.now()
        token_hash = self._tokens.hash_refresh_token(cmd.refresh_token)

        async with self._uow as uow:
            stored = await uow.refresh_tokens.get_by_hash(token_hash)
            if stored is None or stored.is_revoked:
                return
            # Se revoca la familia, no el token: si el usuario cierra sesión, no
            # debe quedar viva ninguna rotación anterior de esa cadena.
            await uow.refresh_tokens.revoke_family(stored.family_id, at=now)
