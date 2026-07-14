"""Health checks.

Dos endpoints distintos porque responden preguntas distintas:

* `/health/live`  — ¿el proceso está vivo? No toca dependencias. Si fallara por
  Postgres, Docker reiniciaría un contenedor sano por culpa de otro servicio.
* `/health/ready` — ¿puede atender tráfico? Sí toca la base de datos.

Confundirlos es la causa clásica de los reinicios en cascada.
"""

from __future__ import annotations

from fastapi import APIRouter, Request, Response, status
from sqlalchemy import text

from viralforge.interfaces.api.deps import SettingsDep
from viralforge.interfaces.api.v1.schemas import HealthResponse

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live", summary="Liveness", response_model=HealthResponse)
async def live(settings: SettingsDep) -> HealthResponse:
    return HealthResponse(
        status="ok",
        version=settings.api.version,
        environment=str(settings.environment),
        database="not_checked",
    )


@router.get("/ready", summary="Readiness", response_model=HealthResponse)
async def ready(request: Request, settings: SettingsDep, response: Response) -> HealthResponse:
    db_status = "ok"
    try:
        factory = request.app.state.session_factory
        async with factory() as session:
            await session.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001 — cualquier fallo aquí significa "no listo"
        db_status = "unavailable"
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return HealthResponse(
        status="ok" if db_status == "ok" else "degraded",
        version=settings.api.version,
        environment=str(settings.environment),
        database=db_status,
    )
