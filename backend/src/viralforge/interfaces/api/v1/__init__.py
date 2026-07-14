"""Versión 1 de la API.

Versionar desde el día uno (arquitectura.md §12): añadir `/v2` después es
trivial si `/v1` ya existe, y es una migración desagradable si no.
"""

from fastapi import APIRouter

from viralforge.interfaces.api.v1 import auth, health, roles, users

router = APIRouter(prefix="/v1")
router.include_router(health.router)
router.include_router(auth.router)
router.include_router(users.router)
router.include_router(roles.router)

__all__ = ["router"]
