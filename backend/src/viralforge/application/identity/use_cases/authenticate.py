"""Login: credenciales → par de tokens."""

from __future__ import annotations

from viralforge.application.common.ports import (
    ClockPort,
    PasswordHasherPort,
    TokenServicePort,
    UnitOfWork,
)
from viralforge.application.identity.dto import AuthenticateCommand, TokenPairView
from viralforge.domain.common.errors import AuthenticationError, ValidationError
from viralforge.domain.identity.entities import RefreshToken
from viralforge.domain.identity.value_objects import Email, PasswordHash

# Hash bcrypt de una contraseña que nadie tiene. Se verifica contra él cuando el
# email no existe, para que "usuario inexistente" y "contraseña mala" tarden lo
# mismo. Sin esto, medir el tiempo de respuesta enumera usuarios registrados.
_DUMMY_HASH = "$2b$12$C6UzMDM.H6dfI/f/IKcEe.6gJ2j.i7Y4E9wZ6WEuVpnHFPXxJ2eOa"


class AuthenticateUser:
    def __init__(
        self,
        *,
        uow: UnitOfWork,
        hasher: PasswordHasherPort,
        tokens: TokenServicePort,
        clock: ClockPort,
    ) -> None:
        self._uow = uow
        self._hasher = hasher
        self._tokens = tokens
        self._clock = clock

    async def execute(self, cmd: AuthenticateCommand) -> TokenPairView:
        now = self._clock.now()

        try:
            email = Email(cmd.email)
        except ValidationError:
            # Un email mal formado es, funcionalmente, un usuario que no existe.
            # Devolver "email inválido" aquí sería otro canal de enumeración.
            self._hasher.verify(cmd.password, _DUMMY_HASH)
            raise AuthenticationError("Credenciales inválidas") from None

        async with self._uow as uow:
            user = await uow.users.get_by_email(email)

            if user is None or not user.can_authenticate():
                self._hasher.verify(cmd.password, _DUMMY_HASH)
                raise AuthenticationError("Credenciales inválidas")

            assert user.password_hash is not None  # garantizado por can_authenticate()
            if not self._hasher.verify(cmd.password, user.password_hash.value):
                raise AuthenticationError("Credenciales inválidas")

            # Si subimos el coste de bcrypt, los hashes viejos se migran solos en
            # el siguiente login del usuario, sin pedirle que cambie nada.
            if self._hasher.needs_rehash(user.password_hash.value):
                user.change_password(PasswordHash(self._hasher.hash(cmd.password)), at=now)
                await uow.users.update(user)

            access, expires_at = self._tokens.issue_access_token(
                user_id=user.id,
                permissions=tuple(sorted(str(p) for p in user.permissions)),
                now=now,
            )

            raw_refresh = self._tokens.generate_refresh_token()
            await uow.refresh_tokens.add(
                RefreshToken.issue(
                    user_id=user.id,
                    token_hash=self._tokens.hash_refresh_token(raw_refresh),
                    ttl=self._tokens.refresh_ttl,
                    at=now,
                )
            )

        return TokenPairView(access_token=access, refresh_token=raw_refresh, expires_at=expires_at)
