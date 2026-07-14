"""Tests de RBAC y del CRUD de usuarios/roles."""

from __future__ import annotations

from httpx import AsyncClient

USERS = "/api/v1/users"
ROLES = "/api/v1/roles"
PERMISSIONS = "/api/v1/permissions"
LOGIN = "/api/v1/auth/login"


async def _crear_usuario_sin_permisos(client: AsyncClient, headers: dict[str, str]) -> dict:
    r = await client.post(
        USERS,
        headers=headers,
        json={
            "email": "pepe@example.com",
            "password": "clavesegura9",
            "full_name": "Pepe",
            "role_names": [],
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


class TestUsersCrud:
    async def test_crear_y_listar(self, client: AsyncClient, auth_headers: dict[str, str]) -> None:
        await _crear_usuario_sin_permisos(client, auth_headers)

        r = await client.get(USERS, headers=auth_headers)
        assert r.status_code == 200
        body = r.json()
        assert body["total"] == 2  # admin + pepe
        assert {u["email"] for u in body["items"]} == {"admin@example.com", "pepe@example.com"}

    async def test_email_duplicado_da_409(
        self, client: AsyncClient, auth_headers: dict[str, str]
    ) -> None:
        await _crear_usuario_sin_permisos(client, auth_headers)

        r = await client.post(
            USERS,
            headers=auth_headers,
            json={
                "email": "pepe@example.com",
                "password": "otraclave12",
                "full_name": "Pepe Bis",
                "role_names": [],
            },
        )
        assert r.status_code == 409
        assert r.json()["code"] == "conflict"

    async def test_password_corta_da_422(
        self, client: AsyncClient, auth_headers: dict[str, str]
    ) -> None:
        r = await client.post(
            USERS,
            headers=auth_headers,
            json={
                "email": "corta@example.com",
                "password": "abc1",
                "full_name": "X",
                "role_names": [],
            },
        )
        assert r.status_code == 422

    async def test_rol_inexistente_da_404(
        self, client: AsyncClient, auth_headers: dict[str, str]
    ) -> None:
        r = await client.post(
            USERS,
            headers=auth_headers,
            json={
                "email": "x@example.com",
                "password": "clavesegura9",
                "full_name": "X",
                "role_names": ["no-existe"],
            },
        )
        assert r.status_code == 404

    async def test_no_puedes_desactivarte_a_ti_mismo(
        self, client: AsyncClient, auth_headers: dict[str, str]
    ) -> None:
        me = (await client.get("/api/v1/auth/me", headers=auth_headers)).json()

        # Sin esta guarda el único admin puede dejarse fuera para siempre.
        r = await client.post(f"{USERS}/{me['id']}/deactivate", headers=auth_headers)
        assert r.status_code == 409


class TestAuthorization:
    async def test_usuario_sin_permisos_recibe_403(
        self, client: AsyncClient, auth_headers: dict[str, str]
    ) -> None:
        await _crear_usuario_sin_permisos(client, auth_headers)

        tokens = (
            await client.post(LOGIN, json={"email": "pepe@example.com", "password": "clavesegura9"})
        ).json()
        pepe_headers = {"Authorization": f"Bearer {tokens['access_token']}"}

        # Autenticado sí; autorizado no. Son cosas distintas.
        assert (await client.get("/api/v1/auth/me", headers=pepe_headers)).status_code == 200

        r = await client.get(USERS, headers=pepe_headers)
        assert r.status_code == 403
        assert r.json()["code"] == "permission_denied"

    async def test_desactivar_a_alguien_le_corta_el_acceso_de_inmediato(
        self, client: AsyncClient, auth_headers: dict[str, str]
    ) -> None:
        """Sin recargar el usuario en cada request, este test fallaría: el access
        token seguiría siendo válido hasta 15 minutos después."""
        pepe = await _crear_usuario_sin_permisos(client, auth_headers)

        tokens = (
            await client.post(LOGIN, json={"email": "pepe@example.com", "password": "clavesegura9"})
        ).json()
        pepe_headers = {"Authorization": f"Bearer {tokens['access_token']}"}
        assert (await client.get("/api/v1/auth/me", headers=pepe_headers)).status_code == 200

        assert (
            await client.post(f"{USERS}/{pepe['id']}/deactivate", headers=auth_headers)
        ).status_code == 200

        # Mismo token de antes, ahora inservible.
        assert (await client.get("/api/v1/auth/me", headers=pepe_headers)).status_code == 401
        # Y sus refresh tokens también murieron.
        assert (
            await client.post(
                "/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
            )
        ).status_code == 401

    async def test_asignar_un_rol_concede_sus_permisos(
        self, client: AsyncClient, auth_headers: dict[str, str]
    ) -> None:
        pepe = await _crear_usuario_sin_permisos(client, auth_headers)

        assert (
            await client.post(
                ROLES,
                headers=auth_headers,
                json={
                    "name": "lector",
                    "description": "solo lectura",
                    "permission_codes": ["users:read"],
                },
            )
        ).status_code == 201

        assert (
            await client.put(
                f"{USERS}/{pepe['id']}/roles", headers=auth_headers, json={"role_names": ["lector"]}
            )
        ).status_code == 200

        tokens = (
            await client.post(LOGIN, json={"email": "pepe@example.com", "password": "clavesegura9"})
        ).json()
        pepe_headers = {"Authorization": f"Bearer {tokens['access_token']}"}

        assert (await client.get(USERS, headers=pepe_headers)).status_code == 200
        # Pero solo eso: lectura, no escritura.
        assert (
            await client.post(
                USERS,
                headers=pepe_headers,
                json={
                    "email": "z@example.com",
                    "password": "clavesegura9",
                    "full_name": "Z",
                    "role_names": [],
                },
            )
        ).status_code == 403


class TestRoles:
    async def test_no_se_puede_crear_un_rol_con_permiso_inventado(
        self, client: AsyncClient, auth_headers: dict[str, str]
    ) -> None:
        # Un permiso fuera del catálogo no protege nada: da falsa sensación de seguridad.
        r = await client.post(
            ROLES,
            headers=auth_headers,
            json={"name": "fantasma", "description": "", "permission_codes": ["cosas:inventadas"]},
        )
        assert r.status_code == 404

    async def test_nombre_de_rol_duplicado_da_409(
        self, client: AsyncClient, auth_headers: dict[str, str]
    ) -> None:
        r = await client.post(
            ROLES,
            headers=auth_headers,
            json={"name": "admin", "description": "", "permission_codes": []},
        )
        assert r.status_code == 409

    async def test_catalogo_de_permisos(
        self, client: AsyncClient, auth_headers: dict[str, str]
    ) -> None:
        r = await client.get(PERMISSIONS, headers=auth_headers)
        assert r.status_code == 200
        assert set(r.json()) >= {"users:read", "users:write", "roles:read", "roles:write"}

    async def test_el_catalogo_no_ofrece_el_comodin(
        self, client: AsyncClient, auth_headers: dict[str, str]
    ) -> None:
        # Existe como fila (el rol admin lo necesita) pero no es concedible,
        # así que anunciarlo sería ofrecer algo que CreateRole rechaza.
        r = await client.get(PERMISSIONS, headers=auth_headers)
        assert "*" not in r.json()

    async def test_no_se_puede_crear_un_rol_con_comodin(
        self, client: AsyncClient, auth_headers: dict[str, str]
    ) -> None:
        """Escalada de privilegios: sin esta guarda, cualquiera con `roles:write`
        se crea un rol con `*`, se lo asigna y ya es superadmin."""
        r = await client.post(
            ROLES,
            headers=auth_headers,
            json={"name": "casi-admin", "description": "", "permission_codes": ["*"]},
        )
        assert r.status_code == 403
        assert r.json()["code"] == "permission_denied"
