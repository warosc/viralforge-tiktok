"""Access tokens JWT + refresh tokens opacos.

**Por qué el refresh NO es un JWT:** un JWT es válido hasta que expira y el
servidor no puede hacer nada al respecto. Para un token de 14 días eso es
inaceptable: no habría logout real ni forma de cortar una sesión robada. El
refresh es un secreto opaco cuyo hash vive en la base de datos, así que revocarlo
es un UPDATE.

El access token sí es JWT y sí es stateless: dura 15 minutos y esa ventana es el
precio que se paga por no consultar la base de datos en cada request.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import jwt

from viralforge.application.common.ports import AccessTokenClaims, TokenServicePort
from viralforge.config import SecuritySettings
from viralforge.domain.common.errors import AuthenticationError

_ISSUER = "viralforge"
_AUDIENCE = "viralforge-api"


class JwtTokenService(TokenServicePort):
    def __init__(self, settings: SecuritySettings) -> None:
        self._secret = settings.secret_key.get_secret_value()
        self._algorithm = settings.algorithm
        self._access_ttl = timedelta(minutes=settings.access_token_ttl_minutes)
        self._refresh_ttl = timedelta(days=settings.refresh_token_ttl_days)

    @property
    def refresh_ttl(self) -> timedelta:
        return self._refresh_ttl

    def issue_access_token(
        self, *, user_id: uuid.UUID, permissions: tuple[str, ...], now: datetime
    ) -> tuple[str, datetime]:
        expires_at = now + self._access_ttl
        payload = {
            "sub": str(user_id),
            "jti": str(uuid.uuid4()),
            "perms": list(permissions),
            "iat": int(now.timestamp()),
            "exp": int(expires_at.timestamp()),
            "iss": _ISSUER,
            "aud": _AUDIENCE,
        }
        return jwt.encode(payload, self._secret, algorithm=self._algorithm), expires_at

    def decode_access_token(self, token: str) -> AccessTokenClaims:
        try:
            payload = jwt.decode(
                token,
                self._secret,
                algorithms=[self._algorithm],  # lista blanca: cierra el ataque `alg: none`
                issuer=_ISSUER,
                audience=_AUDIENCE,
                options={"require": ["exp", "sub", "jti", "iat"]},
            )
        except jwt.ExpiredSignatureError as exc:
            raise AuthenticationError("El token expiró") from exc
        except jwt.InvalidTokenError as exc:
            # Firma mala, audiencia ajena, claims faltantes... El cliente no
            # necesita el detalle, y dárselo solo ayuda a quien está probando.
            raise AuthenticationError("Token inválido") from exc

        try:
            subject = uuid.UUID(payload["sub"])
            jti = uuid.UUID(payload["jti"])
        except (KeyError, ValueError) as exc:
            raise AuthenticationError("Token inválido") from exc

        return AccessTokenClaims(
            subject=subject,
            permissions=tuple(payload.get("perms", [])),
            expires_at=datetime.fromtimestamp(payload["exp"], tz=UTC),
            jti=jti,
        )

    def generate_refresh_token(self) -> str:
        # 256 bits de entropía. No hay diccionario ni fuerza bruta contra esto.
        return secrets.token_urlsafe(32)

    def hash_refresh_token(self, token: str) -> str:
        # SHA-256 y no bcrypt, a propósito: necesitamos buscar el token por
        # índice y bcrypt no es determinista. Es seguro porque el token ya es
        # aleatorio — no hay contraseña débil que proteger.
        return hashlib.sha256(token.encode()).hexdigest()
