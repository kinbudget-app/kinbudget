#!/usr/bin/env bash
# Builds and runs Kinbudget on this computer: http://localhost:8010
# HOST=0.0.0.0 scripts/start.sh also serves phones on the home network. That traffic is not
# encrypted until the app is deployed with HTTPS, so only do it on a network you trust.
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose -f infra/compose.yaml up -d --wait
(cd apps/web && npm install --no-fund --no-audit --silent && npm run --silent build)
cd apps/api
uv run alembic upgrade head
export KINBUDGET_WEB_DIR="$PWD/../web/dist"
exec uv run uvicorn kinbudget_api.main:app --app-dir src --host "${HOST:-127.0.0.1}" --port 8010
