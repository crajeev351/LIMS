# Imperium LIMS — Database Backup & Disaster Recovery Guide

This document describes the automated encrypted backup procedures, retention policies, and step-by-step restoration verification for Imperium LIMS PostgreSQL databases.

---

## 1. Backup Architecture

Database backups run using PostgreSQL custom compressed format (`pg_dump -F c`) followed by AES-256-CBC encryption using PBKDF2:

```
┌────────────────────┐     pg_dump -F c     ┌────────────────────┐     OpenSSL AES-256     ┌────────────────────────┐
│  lims_db Database  │ ───────────────────> │  backup.dump       │ ──────────────────────> │  backup_*.dump.enc     │
└────────────────────┘                      └────────────────────┘                         └────────────────────────┘
```

### Security Guarantees:

- **No Plaintext Backups on Disk:** Raw dump files are wiped immediately upon encryption.
- **Strong Cipher:** OpenSSL `enc -aes-256-cbc` with PBKDF2 key derivation (`-pbkdf2 -iter 100000`).
- **Secret Sourcing:** Sourced from `BACKUP_ENCRYPTION_KEY` in environment variables.

---

## 2. Running a Backup

### Using PowerShell (Windows Host):

```powershell
.\infrastructure\scripts\backup.ps1 -BackupDir "infrastructure\backups" -RetentionDays 7
```

### Using Bash (Linux / CI / Docker):

```bash
./infrastructure/scripts/backup.sh "infrastructure/backups" 7
```

---

## 3. Restoration Procedure

### Using PowerShell (Windows Host):

```powershell
.\infrastructure\scripts\restore.ps1 -EncryptedBackupFile "infrastructure\backups\lims_backup_20261102_120000.dump.enc" -TargetDb "lims_db"
```

### Using Bash (Linux / CI / Docker):

```bash
./infrastructure/scripts/restore.sh "infrastructure/backups/lims_backup_20261102_120000.dump.enc" "lims_db"
```

### Recovery Verification Checklist:

1. Verify database connectivity: `docker compose exec -T postgres pg_isready -d lims_db`
2. Run migration check: `.\infrastructure\scripts\migrate.ps1 -Action current`
3. Check application readiness probe: `curl http://127.0.0.1:8001/health/ready`
