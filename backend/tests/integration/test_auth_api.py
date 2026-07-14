"""Tests de la API de autenticación, extremo a extremo sobre ASGI."""

from __future__ import annotations

from httpx import AsyncClient

from tests.conftest import ADMIN_EMAIL, ADMIN_PASSWORD

LOGIN = "/api/v1/auth/login"
REFRESH = "/api/v1/auth/refresh"
LOGOUT = "/api/v1/auth/logout"
ME = "/api/v1/auth/me"


class TestLogin:
    async def test_login_correcto_devuelve_par_de_tokens(self, client: AsyncClient) -> None:
        r = await client.post(LOGIN, json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})

        assert r.status_code == 200
        body = r.json()
        assert body["token_type"] == "bearer"
        assert body["access_token"] and body["refresh_token"]

    async def test_password_incorrecta_da_401(self, client: AsyncClient) -> None:
        r = await client.post(LOGIN, json={"email": ADMIN_EMAIL, "password": "equivocada"})
        assert r.status_code == 401
        assert r.json()["code"] == "authentication_error"

    async def test_usuario_inexistente_da_el_mismo_401(self, client: AsyncClient) -> None:
        # Idéntico al anterior a propósito: distinguirlos enumera usuarios.
        r = await client.post(LOGIN, json={"email": "nadie@example.com", "password": "loquesea12"})
        assert r.status_code == 401
        assert r.json()["code"] == "authentication_error"

    async def test_el_error_usa_formato_problem_json(self, client: AsyncClient) -> None:
        r = await client.post(LOGIN, json={"email": ADMIN_EMAIL, "password": "mala"})

        assert r.headers["content-type"].startswith("application/problem+json")
        assert r.headers["WWW-Authenticate"] == "Bearer"
        body = r.json()
        assert {"type", "title", "status", "detail", "code"} <= body.keys()
        assert body["correlation_id"]

    async def test_email_malformado_da_422(self, client: AsyncClient) -> None:
        r = await client.post(LOGIN, json={"email": "no-es-email", "password": "x"})
        assert r.status_code == 422
        assert r.json()["code"] == "request_validation_error"


class TestMe:
    async def test_devuelve_el_usuario_y_sus_permisos(
        self, client: AsyncClient, auth_headers: dict[str, str]
    ) -> None:
        r = await client.get(ME, headers=auth_headers)

        assert r.status_code == 200
        body = r.json()
        assert body["email"] == ADMIN_EMAIL
        assert "*" in body["permissions"]  # el admin lleva comodín
        assert [role["name"] for role in body["roles"]] == ["admin"]

    async def test_sin_token_da_401(self, client: AsyncClient) -> None:
        r = await client.get(ME)
        assert r.status_code == 401
        assert r.json()["code"] == "authentication_error"

    async def test_token_basura_da_401(self, client: AsyncClient) -> None:
        r = await client.get(ME, headers={"Authorization": "Bearer no.es.un.jwt"})
        assert r.status_code == 401


class TestRefreshRotation:
    async def test_refresh_devuelve_un_par_nuevo(
        self, client: AsyncClient, admin_tokens: dict[str, str]
    ) -> None:
        r = await client.post(REFRESH, json={"refresh_token": admin_tokens["refresh_token"]})

        assert r.status_code == 200
        assert r.json()["refresh_token"] != admin_tokens["refresh_token"]

    async def test_el_token_canjeado_ya_no_sirve(
        self, client: AsyncClient, admin_tokens: dict[str, str]
    ) -> None:
        original = admin_tokens["refresh_token"]
        assert (await client.post(REFRESH, json={"refresh_token": original})).status_code == 200

        # Un refresh token vale exactamente un uso.
        r = await client.post(REFRESH, json={"refresh_token": original})
        assert r.status_code == 401

    async def test_reusar_un_token_mata_toda_la_familia(
        self, client: AsyncClient, admin_tokens: dict[str, str]
    ) -> None:
        """El escenario que justifica el diseño: robo de refresh token.

        El atacante roba el token 1. El usuario legítimo rota y obtiene el 2. El
        atacante intenta usar el 1 (ya canjeado) → se detecta el reuso y la
        familia entera muere, incluido el 2 que tenía el usuario legítimo.
        Resultado: nadie entra con tokens robados; el legítimo vuelve a hacer
        login. Es el intercambio correcto.
        """
        robado = admin_tokens["refresh_token"]

        legitimo = (await client.post(REFRESH, json={"refresh_token": robado})).json()[
            "refresh_token"
        ]

        # El atacante usa el token viejo.
        assert (await client.post(REFRESH, json={"refresh_token": robado})).status_code == 401

        # Y eso invalida también la sesión buena.
        r = await client.post(REFRESH, json={"refresh_token": legitimo})
        assert r.status_code == 401

    async def test_token_desconocido_da_401(self, client: AsyncClient) -> None:
        r = await client.post(REFRESH, json={"refresh_token": "inventado"})
        assert r.status_code == 401


class TestLogout:
    async def test_logout_invalida_el_refresh(
        self, client: AsyncClient, admin_tokens: dict[str, str]
    ) -> None:
        rt = admin_tokens["refresh_token"]

        assert (await client.post(LOGOUT, json={"refresh_token": rt})).status_code == 204
        assert (await client.post(REFRESH, json={"refresh_token": rt})).status_code == 401

    async def test_logout_es_idempotente(
        self, client: AsyncClient, admin_tokens: dict[str, str]
    ) -> None:
        rt = admin_tokens["refresh_token"]
        assert (await client.post(LOGOUT, json={"refresh_token": rt})).status_code == 204
        # Cerrar sesión dos veces no es un error.
        assert (await client.post(LOGOUT, json={"refresh_token": rt})).status_code == 204

    async def test_logout_de_un_token_inexistente_tambien_da_204(self, client: AsyncClient) -> None:
        assert (await client.post(LOGOUT, json={"refresh_token": "nada"})).status_code == 204
