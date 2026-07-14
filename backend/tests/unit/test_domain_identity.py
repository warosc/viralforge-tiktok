"""Tests del dominio: sin base de datos, sin red, sin framework.

Que estos tests corran en milisegundos es la prueba de que la Clean Architecture
no se filtró. Si algún día necesitan un fixture de Postgres, algo se rompió.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from viralforge.domain.common.errors import ConflictError, ValidationError
from viralforge.domain.identity.entities import RefreshToken, Role, User
from viralforge.domain.identity.value_objects import Email, PasswordHash, PermissionCode

NOW = datetime(2026, 7, 14, 12, 0, tzinfo=UTC)
BCRYPT_SAMPLE = "$2b$04$abcdefghijklmnopqrstuvwxyz0123456789ABCDEFGHIJKLMNOPQRS"


class TestEmail:
    def test_normaliza_a_minusculas_y_recorta(self) -> None:
        assert Email("  Ada@Example.COM ").value == "ada@example.com"

    @pytest.mark.parametrize("bad", ["", "sin-arroba", "a@b", "a b@c.com", "@dominio.com"])
    def test_rechaza_invalidos(self, bad: str) -> None:
        with pytest.raises(ValidationError):
            Email(bad)

    def test_igualdad_por_valor(self) -> None:
        assert Email("a@b.com") == Email("A@B.COM")


class TestPasswordHash:
    def test_rechaza_texto_plano(self) -> None:
        # La razón de existir del VO: que un bug no persista una contraseña en claro.
        with pytest.raises(ValidationError):
            PasswordHash("micontraseña123")

    def test_repr_no_filtra_el_hash(self) -> None:
        assert "2b" not in repr(PasswordHash(BCRYPT_SAMPLE))
        assert repr(PasswordHash(BCRYPT_SAMPLE)) == "PasswordHash(***)"


class TestPermissionCode:
    def test_acepta_formato_recurso_accion(self) -> None:
        assert PermissionCode("users:read").value == "users:read"

    def test_wildcard_es_valido(self) -> None:
        assert PermissionCode.wildcard().is_wildcard

    @pytest.mark.parametrize("bad", ["users", "users:", ":read", "Users:Read1"])
    def test_rechaza_invalidos(self, bad: str) -> None:
        with pytest.raises(ValidationError):
            PermissionCode(bad)


class TestRole:
    def test_exige_nombre(self) -> None:
        with pytest.raises(ValidationError):
            Role(name="   ")

    def test_wildcard_concede_cualquier_permiso(self) -> None:
        admin = Role(name="admin", permissions={PermissionCode.wildcard()})
        assert admin.grants(PermissionCode("videos:publish"))  # ni siquiera existe aún

    def test_rol_normal_solo_concede_lo_suyo(self) -> None:
        editor = Role(name="editor", permissions={PermissionCode("users:read")})
        assert editor.grants(PermissionCode("users:read"))
        assert not editor.grants(PermissionCode("users:write"))

    def test_rol_de_sistema_no_se_puede_borrar(self) -> None:
        # Si se pudiera, la instalación se queda sin admin y sin forma de entrar.
        with pytest.raises(ConflictError):
            Role(name="admin", is_system=True).soft_delete(at=NOW)

    def test_rol_normal_si_se_borra(self) -> None:
        role = Role(name="editor")
        role.soft_delete(at=NOW)
        assert role.is_deleted


class TestUser:
    def _user(self, **kw: object) -> User:
        defaults: dict[str, object] = {
            "email": Email("ada@example.com"),
            "password_hash": PasswordHash(BCRYPT_SAMPLE),
            "full_name": "Ada",
        }
        return User(**{**defaults, **kw})  # type: ignore[arg-type]

    def test_permisos_son_la_union_de_los_roles(self) -> None:
        user = self._user(
            roles={
                Role(name="a", permissions={PermissionCode("users:read")}),
                Role(name="b", permissions={PermissionCode("roles:read")}),
            }
        )
        assert user.permissions == {PermissionCode("users:read"), PermissionCode("roles:read")}

    def test_usuario_inactivo_no_tiene_ningun_permiso(self) -> None:
        # La invariante que hace que "desactivar" signifique algo en todos los caminos.
        user = self._user(roles={Role(name="admin", permissions={PermissionCode.wildcard()})})
        assert user.has_permission(PermissionCode("users:read"))

        user.deactivate(at=NOW)
        assert not user.has_permission(PermissionCode("users:read"))
        assert not user.can_authenticate()

    def test_usuario_borrado_no_tiene_permisos(self) -> None:
        user = self._user(roles={Role(name="admin", permissions={PermissionCode.wildcard()})})
        user.soft_delete(at=NOW)
        assert not user.has_permission(PermissionCode("users:read"))

    def test_sin_password_no_puede_autenticar(self) -> None:
        assert not self._user(password_hash=None).can_authenticate()

    def test_rename_rechaza_vacio(self) -> None:
        with pytest.raises(ValidationError):
            self._user().rename("  ", at=NOW)

    def test_identidad_por_id_no_por_atributos(self) -> None:
        a = self._user()
        b = self._user(full_name="Otro nombre")
        object.__setattr__(b, "id", a.id)
        # Misma entidad con datos distintos: una está desactualizada, no son dos.
        assert a == b

    def test_soft_delete_es_idempotente(self) -> None:
        user = self._user()
        user.soft_delete(at=NOW)
        first = user.deleted_at
        user.soft_delete(at=NOW + timedelta(days=1))
        # Si moviera la fecha, la auditoría mentiría sobre cuándo se borró.
        assert user.deleted_at == first


class TestRefreshToken:
    def _token(self, **kw: object) -> RefreshToken:
        return RefreshToken.issue(
            user_id=kw.get("user_id") or User().id,  # type: ignore[arg-type]
            token_hash="deadbeef",
            ttl=timedelta(days=14),
            at=NOW,
        )

    def test_recien_emitido_es_usable(self) -> None:
        assert self._token().is_usable(at=NOW)

    def test_expira_al_cumplirse_el_ttl(self) -> None:
        token = self._token()
        assert token.is_usable(at=NOW + timedelta(days=13, hours=23))
        assert not token.is_usable(at=NOW + timedelta(days=14))

    def test_revocado_no_es_usable(self) -> None:
        token = self._token()
        token.revoke(at=NOW)
        assert not token.is_usable(at=NOW)

    def test_revocar_dos_veces_no_mueve_la_fecha(self) -> None:
        token = self._token()
        token.revoke(at=NOW)
        token.revoke(at=NOW + timedelta(hours=1))
        assert token.revoked_at == NOW

    def test_la_rotacion_comparte_familia(self) -> None:
        first = self._token()
        second = RefreshToken.issue(
            user_id=first.user_id,
            token_hash="cafe",
            ttl=timedelta(days=14),
            at=NOW,
            family_id=first.family_id,
        )
        # La familia es lo que permite matar toda la cadena ante un reuso.
        assert second.family_id == first.family_id
        assert second.id != first.id
