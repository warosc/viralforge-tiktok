"""Objetos de valor de Identity: inmutables, validados al construirse.

Un VO que existe es un VO válido. Eso quita comprobaciones defensivas de todo el
resto del código: si tienes un `Email`, ya es un email.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from viralforge.domain.common.errors import ValidationError

# Validación deliberadamente laxa. El borde (Pydantic/EmailStr) hace la estricta;
# aquí solo blindamos la invariante para quien construya la entidad sin pasar por
# la API — semillas, migraciones, tests.
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# "recurso:acción" — p.ej. "channels:read". El comodín "*" existe solo para el
# superadmin, ver PermissionCode.wildcard().
_PERMISSION_RE = re.compile(r"^[a-z_]+:[a-z_]+$")


@dataclass(frozen=True, slots=True)
class Email:
    value: str

    def __post_init__(self) -> None:
        v = self.value.strip().lower()
        if not _EMAIL_RE.match(v):
            raise ValidationError(f"Email inválido: {self.value!r}")
        if len(v) > 320:
            raise ValidationError("Email demasiado largo (máx. 320)")
        # frozen=True obliga a esto para normalizar. Es el precio de la inmutabilidad.
        object.__setattr__(self, "value", v)

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class PasswordHash:
    """Solo el hash. La contraseña en claro nunca entra al dominio.

    El dominio no sabe hashear ni comparar: eso vive detrás de `PasswordHasherPort`.
    Aquí solo garantizamos que nadie guarde texto plano por accidente.
    """

    value: str

    def __post_init__(self) -> None:
        if not self.value or not self.value.startswith("$2"):
            raise ValidationError("PasswordHash debe ser un hash bcrypt")

    def __repr__(self) -> str:
        # Que un log accidental no imprima el hash.
        return "PasswordHash(***)"


@dataclass(frozen=True, slots=True)
class PermissionCode:
    """Código estable de permiso, en formato `recurso:acción`."""

    value: str

    WILDCARD = "*"

    def __post_init__(self) -> None:
        v = self.value.strip().lower()
        if v != self.WILDCARD and not _PERMISSION_RE.match(v):
            raise ValidationError(
                f"Permiso inválido: {self.value!r}. Formato esperado 'recurso:accion'"
            )
        object.__setattr__(self, "value", v)

    @classmethod
    def wildcard(cls) -> PermissionCode:
        """El permiso que lo concede todo. Solo para el rol superadmin."""
        return cls(cls.WILDCARD)

    @property
    def is_wildcard(self) -> bool:
        return self.value == self.WILDCARD

    def __str__(self) -> str:
        return self.value


class Permissions:
    """Catálogo de permisos conocidos.

    Un solo lugar donde se declaran. Que sean constantes y no strings sueltos es
    lo que hace que un typo sea un error de import y no un permiso que nunca
    concede nada.

    Las fases siguientes añaden aquí sus permisos (videos:*, trends:*...).
    """

    USERS_READ = PermissionCode("users:read")
    USERS_WRITE = PermissionCode("users:write")
    ROLES_READ = PermissionCode("roles:read")
    ROLES_WRITE = PermissionCode("roles:write")

    @classmethod
    def all(cls) -> tuple[PermissionCode, ...]:
        return tuple(
            v
            for k, v in vars(cls).items()
            if isinstance(v, PermissionCode) and not k.startswith("_")
        )
