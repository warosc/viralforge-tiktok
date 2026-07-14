# ViralForge AI

Plataforma single-tenant que detecta tendencias y las convierte en videos verticales 1080×1920
listos para publicar, con IA.

> **Estado:** fase 2 de 10. El backend base funciona; la IA y el video llegan en las fases 4-8.

## Cómo está organizado el repositorio

Los archivos `NN-*.md` **son briefs de ejecución** (los prompts de cada fase), no documentación de
diseño. Es la confusión fácil de este repo.

El único documento de diseño es **[`arquitectura.md`](arquitectura.md)**, y es la fuente de verdad
que todas las fases deben respetar. Empieza por ahí.

| Fase | Brief | Qué construye | Estado |
| --- | --- | --- | --- |
| 1 | [`01-principal.md`](01-principal.md) | Diseño de arquitectura | ✅ [`arquitectura.md`](arquitectura.md) |
| 2 | [`02-backend.md`](02-backend.md) | Backend base: JWT, RBAC, DI, errores | ✅ [`backend/`](backend/) |
| 3 | [`03-db.md`](03-db.md) | Modelo de datos completo (14 tablas) | ⬜ siguiente |
| 4 | [`04-trend-engine.md`](04-trend-engine.md) | Trend Engine (Google Trends, RSS, Reddit) | ⬜ |
| 5 | [`05-script-service.md`](05-script-service.md) | Script Service (OpenAI, Ollama) | ⬜ |
| 6 | [`06-voice-service.md`](06-voice-service.md) | Voice Service (Piper, ElevenLabs, Kokoro) | ⬜ |
| 7 | [`07-video-builder.md`](07-video-builder.md) | Video Builder (FFmpeg, SRT) | ⬜ |
| 8 | [`08-publisher.md`](08-publisher.md) | Publisher (review queue) | ⬜ |
| 9 | [`09-frontend.md`](09-frontend.md) | Frontend (Next.js, Shadcn) | ⬜ |
| 10 | [`10-docker.md`](10-docker.md) | Infraestructura Docker completa | ⬜ |

## Arrancar

```bash
cp .env.example .env      # ajusta los secretos antes de exponer nada
docker compose up --build
```

- API + Swagger: <http://localhost:8000/api/docs>
- Login inicial: el de `SECURITY_BOOTSTRAP_ADMIN_*` de tu `.env`.

Las migraciones se aplican solas al arrancar. Ver [`backend/README.md`](backend/README.md) para
desarrollo sin Docker.

## Stack

Next.js · FastAPI · SQLAlchemy 2 · Alembic · Celery · Redis · PostgreSQL · MinIO · FFmpeg · Docker

## Principios

Clean Architecture, SOLID, DRY, KISS, DDD donde tiene sentido, Repository Pattern, Dependency
Injection, Provider Pattern, Configuration Pattern.

La regla de dependencia **está verificada, no solo documentada**: `lint-imports` falla el build si
alguien la rompe. Es lo único que impide que Clean Architecture degenere en carpetas con nombres
bonitos (ver [`arquitectura.md` §12](arquitectura.md)).
