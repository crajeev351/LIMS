#!/usr/bin/env bash
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/../.." && pwd)"

cd "${ROOT_DIR}"

if [ ! -f .env ]; then
  echo "[WARN] No .env file found. Copying .env.example to .env..."
  cp .env.example .env
fi

echo "Starting local infrastructure backing services..."
docker compose up -d

echo "Waiting for services to become healthy..."
"${SCRIPT_DIR}/wait-for-healthy.sh"
