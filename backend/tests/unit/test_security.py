"""Tests de los adaptadores de seguridad."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from viralforge.config import SecuritySettings
from viralforge.domain.common.errors import AuthenticationError
from viralforge.infrastructure.security import BcryptPasswordHasher, JwtTokenService

# Tiempo real, no una fecha fija: `decode_access_token` compara `exp` contra el
# reloj del sistema (PyJWT lo hace internamente, no es inyectable). Con un NOW
# fijo, los tokens nacerían expirados en cuanto ese instante quede en el pasado.
# La expiración con reloj controlado se prueba en el dominio, que sí lo inyecta.
NOW = datetime.now(UTC)


class TestBcryptPasswordHasher:
    @pytest.fixture
    def hasher(self) -> BcryptPasswordHasher:
        return BcryptPasswordHasher(rounds=4)

    def test_verifica_la_correcta(self, hasher: BcryptPasswordHasher) -> None:
        assert hasher.verify("secreta123", hasher.hash("secreta123"))

    def test_rechaza_la_incorrecta(self, hasher: BcryptPasswordHasher) -> None:
        assert not hasher.verify("otra", hasher.hash("secreta123"))

    def test_dos_hashes_de_la_misma_clave_difieren(self, hasher: BcryptPasswordHasher) -> None:
        # Salt aleatorio: sin esto, dos usuarios con la misma clave se detectan.
        assert hasher.hash("secreta123") != hasher.hash("secreta123")

    def test_hash_corrupto_devuelve_false_y_no_lanza(self, hasher: BcryptPasswordHasher) -> None:
        # Una fila rota no puede tumbar el login de todos.
        assert not hasher.verify("secreta123", "esto-no-es-un-hash")

    def test_detecta_hash_con_coste_viejo(self) -> None:
        weak = BcryptPasswordHasher(rounds=4).hash("secreta123")
        assert BcryptPasswordHasher(rounds=12).needs_rehash(weak)
        assert not BcryptPasswordHasher(rounds=4).needs_rehash(weak)

    def test_claves_largas_no_colisionan_silenciosamente(
        self, hasher: BcryptPasswordHasher
    ) -> None:
        # bcrypt trunca a 72 bytes. Comprobamos que dentro del límite sigue discriminando.
        base = "x" * 60
        assert not hasher.verify(base + "AAAAAAAAAAAA", hasher.hash(base + "BBBBBBBBBBBB"))


class TestJwtTokenService:
    @pytest.fixture
    def service(self) -> JwtTokenService:
        return JwtTokenService(
            SecuritySettings(
                secret_key="una-clave-de-pruebas-suficientemente-larga",  # type: ignore[arg-type]
                access_token_ttl_minutes=15,
            )
        )

    def test_ida_y_vuelta(self, service: JwtTokenService) -> None:
        uid = uuid.uuid4()
        token, expires_at = service.issue_access_token(
            user_id=uid, permissions=("users:read",), now=NOW
        )
        claims = service.decode_access_token(token)

        assert claims.subject == uid
        assert claims.permissions == ("users:read",)
        assert expires_at == NOW + timedelta(minutes=15)

    def test_token_manipulado_se_rechaza(self, service: JwtTokenService) -> None:
        token, _ = service.issue_access_token(user_id=uuid.uuid4(), permissions=(), now=NOW)
        with pytest.raises(AuthenticationError):
            service.decode_access_token(token[:-3] + "aaa")

    def test_firmado_con_otro_secreto_se_rechaza(self, service: JwtTokenService) -> None:
        otro = JwtTokenService(
            SecuritySettings(secret_key="un-secreto-completamente-distinto-y-largo")  # type: ignore[arg-type]
        )
        token, _ = otro.issue_access_token(user_id=uuid.uuid4(), permissions=(), now=NOW)
        with pytest.raises(AuthenticationError):
            service.decode_access_token(token)

    def test_basura_se_rechaza(self, service: JwtTokenService) -> None:
        with pytest.raises(AuthenticationError):
            service.decode_access_token("no.es.un.jwt")

    def test_refresh_tokens_son_unicos_y_largos(self, service: JwtTokenService) -> None:
        generados = {service.generate_refresh_token() for _ in range(200)}
        assert len(generados) == 200
        assert all(len(t) >= 40 for t in generados)

    def test_hash_de_refresh_es_determinista(self, service: JwtTokenService) -> None:
        # Debe serlo: sin determinismo no hay lookup por índice.
        token = service.generate_refresh_token()
        assert service.hash_refresh_token(token) == service.hash_refresh_token(token)
        assert token not in service.hash_refresh_token(token)
