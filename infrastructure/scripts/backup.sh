#!/usr/bin/env bash
# ==============================================================================
# Imperium LIMS — Automated Encrypted Database Backup Script (Linux / Docker)
# ==============================================================================
set -euo pipefail

BACKUP_DIR="${1:-infrastructure/backups}"
RETENTION_DAYS="${2:-7}"
TIMESTAMP="$(date +%Y%m%d_%H%M%S)"

REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
FULL_BACKUP_DIR="${REPO_ROOT}/${BACKUP_DIR}"
mkdir -p "${FULL_BACKUP_DIR}"

DUMP_FILE="${FULL_BACKUP_DIR}/lims_backup_${TIMESTAMP}.dump"
ENCRYPTED_FILE="${FULL_BACKUP_DIR}/lims_backup_${TIMESTAMP}.dump.enc"
ENCRYPTION_KEY="${BACKUP_ENCRYPTION_KEY:-imperium_lims_backup_encryption_passphrase_placeholder}"

echo ">> [Backup] Starting PostgreSQL backup for 'lims_db'..."

# 1. Execute pg_dump via Docker postgres container
docker compose exec -T postgres pg_dump -U postgres -d lims_db -F c -b -f /tmp/backup.dump
docker compose cp postgres:/tmp/backup.dump "${DUMP_FILE}"
docker compose exec -T postgres rm -f /tmp/backup.dump

# 2. Encrypt backup with OpenSSL AES-256-CBC
echo ">> [Backup] Encrypting backup with OpenSSL AES-256-CBC..."
openssl enc -aes-256-cbc -salt -pbkdf2 -iter 100000 -in "${DUMP_FILE}" -out "${ENCRYPTED_FILE}" -pass "pass:${ENCRYPTION_KEY}"
rm -f "${DUMP_FILE}"

echo ">> [Backup] Encrypted backup created: ${ENCRYPTED_FILE}"

# 3. Retention policy: Remove backups older than RETENTION_DAYS
find "${FULL_BACKUP_DIR}" -name "*.dump.enc" -type f -mtime +"${RETENTION_DAYS}" -delete
echo ">> [Backup] Retention cleanup complete."
