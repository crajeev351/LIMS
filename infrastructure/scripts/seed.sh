#!/usr/bin/env bash
# ==============================================================================
# Imperium LIMS — Database Seeding Script (Module 1 Baseline)
# ==============================================================================
set -euo pipefail

echo ">> [Seed] Seeding Module 1 baseline configuration..."

if command -v docker >/dev/null 2>&1 && docker compose ps api 2>/dev/null | grep -q "Up"; then
    echo ">> [Seed] Executing seed via running Docker 'api' container..."
    docker compose exec -T api python scripts/seed.py
else
    echo ">> [Seed] Executing seed via local environment..."
    cd "$(dirname "$0")/../../apps/api"
    uv run python scripts/seed.py
fi

echo ">> [Seed] Seeding completed successfully."
