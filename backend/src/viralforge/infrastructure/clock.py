"""Relojes."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from viralforge.application.common.ports import ClockPort, IdGeneratorPort


class SystemClock(ClockPort):
    def now(self) -> datetime:
        return datetime.now(UTC)


class FixedClock(ClockPort):
    """Reloj de tests: el tiempo solo avanza si tú lo mueves.

    Es lo que permite probar "el token expiró a los 15 minutos" sin esperar 15
    minutos, y de forma determinista.
    """

    def __init__(self, instant: datetime) -> None:
        self._instant = instant

    def now(self) -> datetime:
        return self._instant

    def advance(self, **kwargs: float) -> None:
        from datetime import timedelta

        self._instant += timedelta(**kwargs)

    def set(self, instant: datetime) -> None:
        self._instant = instant


class UuidGenerator(IdGeneratorPort):
    def new_id(self) -> uuid.UUID:
        return uuid.uuid4()
