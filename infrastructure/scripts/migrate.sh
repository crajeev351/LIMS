#!/usr/bin/env bash
# ==============================================================================
# Imperium LIMS — Database Migration Script (Docker / Linux)
#
# Runs Alembic schema migrations using the dedicated MIGRATION role.
# ==============================================================================
set -euo pipefail

ACTION="${1:-upgrade}"
TARGET="${2:-head}"

echo ">> [Migrations] Running database migration '${ACTION}' to '${TARGET}'..."

if command -v docker >/dev/null 2>&1 && docker compose ps api 2>/dev/null | grep -q "Up"; then
    echo ">> [Migrations] Executing via running Docker 'api' container..."
    docker compose exec -T api alembic "${ACTION}" "${TARGET}"
else
    echo ">> [Migrations] Executing via local environment..."
    cd "$(dirname "$0")/../../apps/api"
    uv run alembic "${ACTION}" "${TARGET}"
fi

echo ">> [Migrations] Database migration completed successfully."
