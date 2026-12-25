#!/usr/bin/env bash
# First run: creates the database, starting categories and the family login.
# Run it again to change the password.
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose -f infra/compose.yaml up -d --wait
cd apps/api
uv run alembic upgrade head
PYTHONPATH=src exec uv run python -m kinbudget_api.setup
