#!/usr/bin/env bash
# Lint, types and all tests. Uses its own databases, never the real one.
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose -f infra/compose.yaml up -d --wait
docker compose -f infra/compose.yaml exec -T db createdb -U kinbudget kinbudget_test 2>/dev/null </dev/null || true
(cd apps/api && uv run ruff check . ../../tools && uv run ruff format --check . ../../tools && uv run mypy && uv run pytest -q)
cd apps/web
npx tsc
npx eslint .
npx vitest run
npx vite build
npx playwright test
PHONE=1 npx playwright test
echo "All checks passed."
