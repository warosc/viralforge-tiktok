"""Jerarquía de errores del dominio.

Estas son las únicas excepciones que el dominio lanza. La capa `interfaces` las
mapea a HTTP en un solo sitio (arquitectura.md §13); por eso ningún endpoint
necesita su propio try/except.
"""

from __future__ import annotations


class DomainError(Exception):
    """Raíz de todo error de negocio.

    `code` es estable y apto para máquinas: el frontend puede ramificar sobre él
    sin parsear mensajes en español.
    """

    code: str = "domain_error"

    def __init__(self, message: str, *, details: dict[str, object] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class ValidationError(DomainError):
    """Un valor no cumple una regla del dominio (no un formato: eso se valida en el borde)."""

    code = "validation_error"


class NotFoundError(DomainError):
    """Se pidió algo que no existe."""

    code = "not_found"


class ConflictError(DomainError):
    """El estado actual no permite la operación (duplicado, carrera perdida...)."""

    code = "conflict"


class InvalidStateTransitionError(ConflictError):
    """Se intentó una transición que la máquina de estados no permite."""

    code = "invalid_state_transition"


class PermissionDeniedError(DomainError):
    """El actor está autenticado pero no autorizado."""

    code = "permission_denied"


class AuthenticationError(DomainError):
    """El actor no pudo probar quién es."""

    code = "authentication_error"
