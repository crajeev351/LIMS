#!/usr/bin/env bash
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/../.." && pwd)"

cd "${ROOT_DIR}"

echo "================================================================="
echo "WARNING: DESTRUCTIVE ACTION"
echo "This will stop all containers and PERMANENTLY ERASE all local data"
echo "(Postgres databases, Redis caches, and MinIO storage volumes)."
echo "================================================================="
read -r -p "Are you sure you want to reset your local development environment? [y/N]: " confirm

if [[ "$confirm" =~ ^[Yy]$ ]]; then
  echo "Tearing down containers and deleting named volumes..."
  docker compose down -v --remove-orphans

  echo "Restarting fresh backing infrastructure..."
  docker compose up -d

  echo "Waiting for services to become healthy..."
  "${SCRIPT_DIR}/wait-for-healthy.sh"

  echo "Development environment has been cleanly reset."
else
  echo "Reset cancelled."
  exit 0
fi
