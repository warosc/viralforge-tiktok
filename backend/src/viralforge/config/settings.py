"""Configuration Pattern — la única puerta de entrada del entorno al proceso.

Reglas (arquitectura.md §8):

* Un solo objeto ``Settings``, compuesto por settings de dominio.
* Nadie fuera de este paquete lee ``os.getenv``; ruff lo prohíbe.
* Fail fast: si falta algo requerido, el proceso no arranca.
* Los secretos son ``SecretStr`` para que no se filtren en logs ni en repr.
"""

from __future__ import annotations

from enum import StrEnum
from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, SecretStr, computed_field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Environment(StrEnum):
    LOCAL = "local"
    CI = "ci"
    STAGING = "staging"
    PRODUCTION = "production"


class _Base(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


class DatabaseSettings(_Base):
    model_config = SettingsConfigDict(env_prefix="POSTGRES_", env_file=".env", extra="ignore")

    host: str = "localhost"
    port: int = 5432
    user: str = "viralforge"
    password: SecretStr = SecretStr("viralforge")
    db: str = "viralforge"

    echo: bool = False
    pool_size: int = 10
    max_overflow: int = 5

    # repr=False es de seguridad, no de estética: los computed_field entran en el
    # repr por defecto, y este contiene la contraseña en claro. Sin esto, el
    # SecretStr de arriba no sirve de nada — cualquier log que imprima el objeto
    # de settings (un traceback de arranque, un endpoint de diagnóstico) filtra
    # las credenciales de la base de datos.
    @computed_field(repr=False)  # type: ignore[prop-decorator]
    @property
    def url(self) -> str:
        """DSN async. Es el único: Alembic también corre en modo async (env.py),
        así que no hace falta arrastrar psycopg2 solo para migrar."""
        pwd = self.password.get_secret_value()
        return f"postgresql+asyncpg://{self.user}:{pwd}@{self.host}:{self.port}/{self.db}"


class SecuritySettings(_Base):
    model_config = SettingsConfigDict(env_prefix="SECURITY_", env_file=".env", extra="ignore")

    # Sin default a propósito: arrancar producción con un secreto de ejemplo es
    # peor que no arrancar. Ver el validador de Settings más abajo.
    secret_key: SecretStr = SecretStr("dev-insecure-change-me")
    algorithm: Literal["HS256", "HS512"] = "HS256"

    access_token_ttl_minutes: int = Field(default=15, ge=1, le=1440)
    refresh_token_ttl_days: int = Field(default=14, ge=1, le=365)

    bcrypt_rounds: int = Field(default=12, ge=4, le=16)

    # Semilla del primer usuario. Sin ella no hay forma de entrar a una instalación nueva.
    #
    # OJO con el dominio: `EmailStr` (email-validator) rechaza los dominios de uso
    # especial de la RFC 2606 — .local, .localhost, .test, .invalid, .example. Un
    # admin sembrado con `admin@viralforge.local` se crea bien y luego NO puede
    # hacer login nunca, porque el login valida el email en el borde.
    bootstrap_admin_email: str = "admin@viralforge.ai"
    bootstrap_admin_password: SecretStr = SecretStr("admin12345")


class APISettings(_Base):
    model_config = SettingsConfigDict(env_prefix="API_", env_file=".env", extra="ignore")

    title: str = "ViralForge AI"
    version: str = "0.1.0"
    prefix: str = "/api"
    docs_enabled: bool = True

    # `NoDecode` es obligatorio aquí. Por defecto pydantic-settings intenta
    # json.loads() sobre el valor crudo de una env var de tipo complejo, ANTES de
    # que corra cualquier validador — así que `API_CORS_ORIGINS=http://localhost:3000`
    # explota con un SettingsError de parseo antes de llegar a `_split_csv`.
    # NoDecode desactiva ese decode y deja pasar el string tal cual.
    #
    # Solo se manifiesta con env vars reales: los tests que construyen
    # `APISettings(cors_origins=[...])` nunca pasan por ese decode.
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:3000"]
    )

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_csv(cls, v: object) -> object:
        # Las env vars son strings; "a,b" debe llegar como lista.
        if isinstance(v, str):
            return [o.strip() for o in v.split(",") if o.strip()]
        return v


class LoggingSettings(_Base):
    model_config = SettingsConfigDict(env_prefix="LOG_", env_file=".env", extra="ignore")

    level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    json_format: bool = True


class Settings(_Base):
    environment: Environment = Environment.LOCAL

    db: DatabaseSettings = Field(default_factory=DatabaseSettings)
    security: SecuritySettings = Field(default_factory=SecuritySettings)
    api: APISettings = Field(default_factory=APISettings)
    logging: LoggingSettings = Field(default_factory=LoggingSettings)

    @property
    def is_production(self) -> bool:
        return self.environment is Environment.PRODUCTION

    @field_validator("environment", mode="after")
    @classmethod
    def _noop(cls, v: Environment) -> Environment:
        return v

    def model_post_init(self, __context: object) -> None:
        """Fail fast: producción no arranca con valores de desarrollo.

        Un contenedor que muere al arrancar es infinitamente mejor que uno que
        firma tokens con "dev-insecure-change-me" durante seis meses.
        """
        if not self.is_production:
            return

        problems: list[str] = []
        if self.security.secret_key.get_secret_value() == "dev-insecure-change-me":
            problems.append("SECURITY_SECRET_KEY sigue con el valor de desarrollo")
        if len(self.security.secret_key.get_secret_value()) < 32:
            problems.append("SECURITY_SECRET_KEY debe tener al menos 32 caracteres")
        if self.security.bootstrap_admin_password.get_secret_value() == "admin12345":
            problems.append("SECURITY_BOOTSTRAP_ADMIN_PASSWORD sigue con el valor de ejemplo")
        if self.db.password.get_secret_value() == "viralforge":
            problems.append("POSTGRES_PASSWORD sigue con el valor de ejemplo")

        if problems:
            raise ValueError(
                "Configuración insegura para producción:\n  - " + "\n  - ".join(problems)
            )


@lru_cache
def get_settings() -> Settings:
    """Punto único de construcción. Cacheado: leer el entorno una vez por proceso.

    En tests se limpia con ``get_settings.cache_clear()``.
    """
    return Settings()
