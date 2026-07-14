# ViralForge AI — Backend

Fase 2 del proyecto ([`02-backend.md`](../02-backend.md)). Backend base: sin IA, sin video.

El diseño que gobierna este código está en [`arquitectura.md`](../arquitectura.md).

## Estructura

```text
src/viralforge/
├── domain/          # entidades, VOs, puertos de repositorio — sin frameworks
├── application/     # casos de uso, DTOs, puertos — sin ORM ni web
├── infrastructure/  # SQLAlchemy, JWT, bcrypt, logging — implementa los puertos
├── interfaces/      # FastAPI: routers, DI, errores
└── config/          # Settings — único lugar que lee el entorno
```

La regla de dependencia apunta hacia adentro y **está verificada**: `lint-imports`
falla el build si alguien la rompe.

## Desarrollo

```bash
python -m venv .venv && . .venv/Scripts/activate   # Linux/mac: . .venv/bin/activate
pip install -e ".[dev]"

pytest                    # tests
ruff check . && ruff format --check .
mypy src
lint-imports              # contrato de capas
```

## Docker

Desde la raíz del repo:

```bash
cp .env.example .env
docker compose up --build
```

- API + Swagger: <http://localhost:8000/api/docs>
- Login inicial: el de `SECURITY_BOOTSTRAP_ADMIN_*` en tu `.env`.

Las migraciones las aplica el entrypoint antes de arrancar uvicorn.

## Migraciones

```bash
alembic revision --autogenerate -m "descripcion"
alembic upgrade head
alembic downgrade -1
```

Máximo una migración por PR (arquitectura.md §12).
