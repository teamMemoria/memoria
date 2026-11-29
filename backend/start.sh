#!/usr/bin/env sh
# Starts the API only. Migrations are a separate step that runs before this one,
# as the admin user: Railway's pre-deploy command, or the Compose setup service.
set -eu
cd "$(dirname "$0")"
exec uv run uvicorn backend.main:app --host 0.0.0.0 --port "${PORT:-8000}" "$@"
