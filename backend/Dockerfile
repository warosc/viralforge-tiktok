# Multi-stage: el toolchain de compilación no llega a la imagen final
# (arquitectura.md §11.2).

# ---------------------------------------------------------------- builder
FROM python:3.12-slim AS builder

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /build

RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential \
    && rm -rf /var/lib/apt/lists/*

# Las dependencias van primero y el código después: así un cambio de una línea
# no reinstala el mundo. Orden por volatilidad.
COPY pyproject.toml README.md ./
COPY src/viralforge/__init__.py src/viralforge/__init__.py
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --upgrade pip \
    && /opt/venv/bin/pip install .

COPY src/ src/
RUN /opt/venv/bin/pip install --no-deps .

# ---------------------------------------------------------------- runtime
FROM python:3.12-slim AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/opt/venv/bin:$PATH"

# curl es para el HEALTHCHECK. Nada más: asyncpg no necesita libpq.
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 1000 viralforge

COPY --from=builder /opt/venv /opt/venv

WORKDIR /app
COPY --chown=viralforge:viralforge alembic.ini ./
COPY --chown=viralforge:viralforge migrations/ ./migrations/
COPY --chown=viralforge:viralforge src/ ./src/
COPY --chown=viralforge:viralforge docker-entrypoint.sh /usr/local/bin/

RUN chmod +x /usr/local/bin/docker-entrypoint.sh

# Nunca root (arquitectura.md §11.2).
USER viralforge

EXPOSE 8000

# Liveness, no readiness: este check dice si el proceso vive. Si consultara
# Postgres, Docker reiniciaría un backend sano porque la base tardó en levantar.
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS http://localhost:8000/api/v1/health/live || exit 1

ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["uvicorn", "viralforge.interfaces.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
