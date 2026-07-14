#!/usr/bin/env sh
#
# Migra y arranca.
#
# Las migraciones corren AQUÍ y no en el lifespan de la app: con varias réplicas,
# migrar dentro del proceso significa N procesos migrando a la vez sobre la misma
# base. Aquí, con un solo contenedor de arranque, es una operación serializada.
#
set -eu

echo "[entrypoint] esperando a Postgres en ${POSTGRES_HOST:-postgres}:${POSTGRES_PORT:-5432}..."
python - <<'PY'
import os
import socket
import sys
import time

host = os.getenv("POSTGRES_HOST", "postgres")
port = int(os.getenv("POSTGRES_PORT", "5432"))
deadline = time.monotonic() + 60

while time.monotonic() < deadline:
    try:
        with socket.create_connection((host, port), timeout=2):
            print("[entrypoint] Postgres responde")
            sys.exit(0)
    except OSError:
        time.sleep(1)

print(f"[entrypoint] Postgres no respondió en {host}:{port} tras 60s", file=sys.stderr)
sys.exit(1)
PY

echo "[entrypoint] aplicando migraciones..."
alembic upgrade head

echo "[entrypoint] arrancando: $*"
exec "$@"
