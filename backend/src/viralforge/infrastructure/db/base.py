"""Base declarativa y mixins comunes.

03-db.md exige UUID, soft delete, auditoría, created_at y updated_at en todo.
Se resuelve con mixins para que ninguna tabla futura pueda olvidarlos.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any, ClassVar

from sqlalchemy import DateTime, Dialect, MetaData, TypeDecorator, Uuid, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import TypeEngine


class UtcDateTime(TypeDecorator[datetime]):
    """DateTime que SIEMPRE entrega tz-aware en UTC, sea cual sea el backend.

    Postgres con TIMESTAMPTZ ya devuelve aware; SQLite (el de los tests) devuelve
    naive y entonces cualquier comparación contra `datetime.now(UTC)` revienta con
    "can't compare offset-naive and offset-aware datetimes". Sin este decorador,
    los tests probarían un comportamiento distinto al de producción — que es la
    peor clase de test.

    Al escribir rechaza los naive en vez de asumir una zona: adivinar es cómo se
    guardan timestamps con seis horas de error.
    """

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError(
                f"Se intentó persistir un datetime naive: {value!r}. "
                f"El dominio siempre trabaja en UTC con tzinfo."
            )
        return value.astimezone(UTC)

    def process_result_value(self, value: Any, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            # SQLite: lo guardado era UTC, solo perdió la etiqueta.
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


# Convención de nombres explícita: sin esto, Alembic autogenera constraints con
# nombres que dependen del backend y las migraciones dejan de ser reproducibles.
NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)

    # Un solo sitio decide cómo se mapean estos tipos. Así ninguna tabla futura
    # puede declarar un `Mapped[datetime]` que se salte la normalización a UTC.
    type_annotation_map: ClassVar[dict[Any, TypeEngine[Any]]] = {
        # `Uuid` genérico y no el de postgresql: renderiza UUID nativo en Postgres
        # y CHAR(32) en SQLite, sin que el modelo tenga que saber dónde corre.
        uuid.UUID: Uuid(as_uuid=True),
        datetime: UtcDateTime(),
    }


class UUIDPk:
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)


class Timestamps:
    # Sin DateTime() explícito: el type_annotation_map de Base ya resuelve
    # `datetime` a UtcDateTime. Declararlo aquí lo saltaría.
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now(), nullable=False
    )


class SoftDelete:
    """Borrado lógico.

    `deleted_at IS NULL` significa vivo. Se indexa parcialmente en las tablas
    donde importa: la inmensa mayoría de las consultas filtran por vivos, y un
    índice sobre toda la columna desperdiciaría espacio en filas borradas que
    nadie consulta.
    """

    deleted_at: Mapped[datetime | None] = mapped_column(nullable=True, default=None)


class Audit:
    """Quién tocó la fila. Nullable porque las semillas y los jobs no tienen actor
    humano — y forzar un usuario sintético para el sistema haría que la auditoría
    mienta."""

    created_by: Mapped[uuid.UUID | None] = mapped_column(nullable=True, default=None)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(nullable=True, default=None)
