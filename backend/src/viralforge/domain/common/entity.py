"""Bloques base de entidades y agregados.

Sin ORM, sin Pydantic: dataclasses de la stdlib. Si algo aquí necesitara una
librería externa, sería señal de que la responsabilidad está en la capa
equivocada.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime


def new_id() -> uuid.UUID:
    """UUID4 para identidad de entidades (03-db.md exige UUID en todas las tablas)."""
    return uuid.uuid4()


def utcnow() -> datetime:
    """Ahora, siempre con tzinfo.

    Los casos de uso NO deben llamar esto: reciben un ClockPort para que el tiempo
    sea testeable. Existe para defaults de entidades creadas en tests y semillas.
    """
    return datetime.now(UTC)


@dataclass(eq=False)
class Entity:
    """Identidad por ID, no por valor.

    `eq=False` es deliberado: dos entidades son la misma si comparten ID, aunque
    sus atributos difieran (una está desactualizada). La igualdad estructural
    de dataclass daría exactamente la respuesta contraria.
    """

    id: uuid.UUID = field(default_factory=new_id)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Entity):
            return NotImplemented
        if type(self) is not type(other):
            return False
        return self.id == other.id

    def __hash__(self) -> int:
        return hash((type(self).__name__, self.id))


@dataclass(eq=False)
class AggregateRoot(Entity):
    """Raíz de agregado: la única entidad de su grupo que un repositorio maneja.

    Marca la frontera de consistencia y de transacción (arquitectura.md §4.3):
    una transacción toca un solo agregado.
    """

    created_at: datetime = field(default_factory=utcnow)
    updated_at: datetime = field(default_factory=utcnow)
    deleted_at: datetime | None = None

    @property
    def is_deleted(self) -> bool:
        return self.deleted_at is not None

    def soft_delete(self, *, at: datetime) -> None:
        """Borrado lógico (03-db.md lo exige en todas las tablas).

        Idempotente: volver a borrar no mueve la fecha original. Si lo hiciera,
        la auditoría mentiría sobre cuándo se borró de verdad.
        """
        if self.deleted_at is None:
            self.deleted_at = at
            self.updated_at = at

    def restore(self, *, at: datetime) -> None:
        if self.deleted_at is not None:
            self.deleted_at = None
            self.updated_at = at

    def touch(self, *, at: datetime) -> None:
        self.updated_at = at
