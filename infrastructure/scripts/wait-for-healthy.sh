#!/usr/bin/env bash
set -e

MAX_WAIT_SECONDS=60
START_TIME=$(date +%s)
SERVICES=("lims_postgres" "lims_redis" "lims_minio" "lims_mailpit")

echo "Polling container health status (Timeout: ${MAX_WAIT_SECONDS}s)..."

for service in "${SERVICES[@]}"; do
  while true; do
    CURRENT_TIME=$(date +%s)
    ELAPSED=$((CURRENT_TIME - START_TIME))

    if [ "$ELAPSED" -ge "$MAX_WAIT_SECONDS" ]; then
      echo "[ERROR] Timed out waiting for ${service} to become healthy."
      docker compose ps
      docker logs "${service}" --tail 20
      exit 1
    fi

    # Check container health status via Docker inspect
    STATUS=$(docker inspect --format='{{json .State.Health.Status}}' "${service}" 2>/dev/null || echo '"not_found"')

    if [ "${STATUS}" == '"healthy"' ]; then
      echo "[OK] Service ${service} is HEALTHY."
      break
    elif [ "${STATUS}" == '"unhealthy"' ]; then
      echo "[ERROR] Service ${service} reported UNHEALTHY."
      docker logs "${service}" --tail 30
      exit 1
    else
      echo "Waiting for ${service} (current status: ${STATUS}, elapsed: ${ELAPSED}s)..."
      sleep 3
    fi
  done
done

echo "All infrastructure backing services are healthy and ready."
