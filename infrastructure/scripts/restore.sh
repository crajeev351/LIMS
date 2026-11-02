#!/usr/bin/env bash
# ==============================================================================
# Imperium LIMS — Encrypted Database Restore Script (Linux / Docker)
# ==============================================================================
set -euo pipefail

ENCRYPTED_BACKUP_FILE="${1:-}"
TARGET_DB="${2:-lims_db}"

if [[ -z "${ENCRYPTED_BACKUP_FILE}" || ! -f "${ENCRYPTED_BACKUP_FILE}" ]]; then
    echo "ERROR: Encrypted backup file does not exist: '${ENCRYPTED_BACKUP_FILE}'"
    exit 1
fi

ENCRYPTION_KEY="${BACKUP_ENCRYPTION_KEY:-imperium_lims_backup_encryption_passphrase_placeholder}"
DECRYPTED_DUMP="${ENCRYPTED_BACKUP_FILE%.enc}.temp.dump"

echo ">> [Restore] Decrypting backup file..."
openssl enc -d -aes-256-cbc -pbkdf2 -iter 100000 -in "${ENCRYPTED_BACKUP_FILE}" -out "${DECRYPTED_DUMP}" -pass "pass:${ENCRYPTION_KEY}"

cleanup() {
    rm -f "${DECRYPTED_DUMP}"
    docker compose exec -T postgres rm -f /tmp/restore.dump >/dev/null 2>&1 || true
}
trap cleanup EXIT

echo ">> [Restore] Transferring dump to postgres container..."
docker compose cp "${DECRYPTED_DUMP}" postgres:/tmp/restore.dump

echo ">> [Restore] Executing pg_restore into database '${TARGET_DB}'..."
docker compose exec -T postgres pg_restore -U postgres -d "${TARGET_DB}" --clean --if-exists --no-owner --no-privileges /tmp/restore.dump

echo ">> [Restore] Database restored successfully."
