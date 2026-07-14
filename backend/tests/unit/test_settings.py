"""Tests de configuración.

Estos tests construyen Settings **desde variables de entorno reales**, no pasando
kwargs. Es una distinción que importa: pydantic-settings aplica decodificadores a
los valores del entorno que no se aplican a los kwargs, así que un test que solo
hace `APISettings(cors_origins=[...])` no prueba el camino que corre en Docker.
"""

from __future__ import annotations

import pytest

from viralforge.config import APISettings, Environment, SecuritySettings, Settings


class TestCorsOriginsFromEnv:
    def test_una_sola_origin(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("API_CORS_ORIGINS", "http://localhost:3000")
        assert APISettings().cors_origins == ["http://localhost:3000"]

    def test_lista_separada_por_comas(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("API_CORS_ORIGINS", "http://a.com, http://b.com")
        assert APISettings().cors_origins == ["http://a.com", "http://b.com"]

    def test_vacia(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("API_CORS_ORIGINS", "")
        assert APISettings().cors_origins == []

    def test_el_formato_es_csv_no_json(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Documenta el contrato: CSV, no JSON.

        Con NoDecode el JSON no se interpreta, se trocea por comas como cualquier
        otro string. El resultado es basura, pero explícita y sin excepción. Lo
        importante es que quede escrito: `.env.example` usa CSV.
        """
        monkeypatch.setenv("API_CORS_ORIGINS", '["http://a.com","http://b.com"]')
        assert APISettings().cors_origins == ['["http://a.com"', '"http://b.com"]']


class TestProductionFailFast:
    """Producción no debe arrancar con valores de desarrollo.

    Un contenedor que muere al arrancar es infinitamente mejor que uno que firma
    tokens con "dev-insecure-change-me" durante seis meses.
    """

    def test_arranca_con_secretos_buenos(self) -> None:
        from viralforge.config import DatabaseSettings

        settings = Settings(
            environment=Environment.PRODUCTION,
            db=DatabaseSettings(password="password-real-de-postgres"),  # type: ignore[arg-type]
            security=SecuritySettings(
                secret_key="un-secreto-de-produccion-suficientemente-largo-32",  # type: ignore[arg-type]
                bootstrap_admin_password="una-clave-de-admin-decente",  # type: ignore[arg-type]
            ),
        )
        assert settings.is_production

    def test_rechaza_el_password_de_postgres_de_ejemplo(self) -> None:
        with pytest.raises(ValueError, match="POSTGRES_PASSWORD"):
            Settings(
                environment=Environment.PRODUCTION,
                security=SecuritySettings(
                    secret_key="un-secreto-de-produccion-suficientemente-largo-32",  # type: ignore[arg-type]
                    bootstrap_admin_password="una-clave-de-admin-decente",  # type: ignore[arg-type]
                ),
            )

    def test_rechaza_el_secret_key_de_desarrollo(self) -> None:
        with pytest.raises(ValueError, match="valor de desarrollo"):
            Settings(
                environment=Environment.PRODUCTION,
                security=SecuritySettings(),  # deja los defaults de dev
            )

    def test_rechaza_secret_key_corto(self) -> None:
        with pytest.raises(ValueError, match="32 caracteres"):
            Settings(
                environment=Environment.PRODUCTION,
                security=SecuritySettings(
                    secret_key="corto",  # type: ignore[arg-type]
                    bootstrap_admin_password="una-clave-de-admin-decente",  # type: ignore[arg-type]
                ),
            )

    def test_local_no_valida_nada_de_esto(self) -> None:
        # En desarrollo los defaults inseguros son una comodidad, no un riesgo.
        assert Settings(environment=Environment.LOCAL, security=SecuritySettings())


class TestDatabaseUrl:
    def test_construye_dsn_async(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from viralforge.config import DatabaseSettings

        monkeypatch.setenv("POSTGRES_HOST", "db.interno")
        monkeypatch.setenv("POSTGRES_PORT", "6543")
        monkeypatch.setenv("POSTGRES_USER", "vf")
        monkeypatch.setenv("POSTGRES_PASSWORD", "s3cr3t")
        monkeypatch.setenv("POSTGRES_DB", "viralforge")

        assert DatabaseSettings().url == "postgresql+asyncpg://vf:s3cr3t@db.interno:6543/viralforge"

    def test_el_password_no_se_filtra_en_repr(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from viralforge.config import DatabaseSettings

        monkeypatch.setenv("POSTGRES_PASSWORD", "s3cr3t-no-mostrar")
        assert "s3cr3t-no-mostrar" not in repr(DatabaseSettings())
