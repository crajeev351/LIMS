# Runbook: Database Backup and Disaster Recovery

## Purpose

Procedures for executing physical and logical PostgreSQL database backups, Point-In-Time Recovery (PITR), and disaster recovery validation in compliance with Spec Sections 0.13 and Database Runbooks.

## Backup Policies

- **Logical Full Dumps**: Executed daily at 00:00 UTC with `pg_dump` compressed format (`.dump`).
- **Continuous Archiving**: Write-Ahead Logging (WAL) files continuously archived to secure remote storage (e.g. S3 / GCS bucket with immutable object locking).
- **Retention**: Daily backups retained 30 days; weekly backups retained 12 weeks; monthly backups retained 7 years (regulatory compliance for diagnostic and clinical data).

## Step-by-Step Procedure

### 1. Manual Logical Backup

Execute standard compressed database dump:

```bash
pg_dump -h $DB_HOST -p 5432 -U $DB_USER -d lims -Fc -f "/var/backups/lims_$(date +%Y%m%d_%H%M%S).dump"
```

Verify exit code 0 and non-empty archive file size.

### 2. Full Restoration from Logical Dump

1. Stop API instances to terminate active connections:
   ```bash
   docker stop lims_api lims_celery_worker lims_celery_beat
   ```
2. Drop and recreate target database:
   ```bash
   dropdb -h $DB_HOST -U $DB_USER --if-exists lims
   createdb -h $DB_HOST -U $DB_USER -O lims_app lims
   ```
3. Restore schema and data using `pg_restore`:
   ```bash
   pg_restore -h $DB_HOST -U $DB_USER -d lims --clean --if-exists --no-owner --role=lims_app "/var/backups/lims_<TIMESTAMP>.dump"
   ```
4. Run Alembic migration check to confirm schema aligns with current codebase:
   ```bash
   alembic upgrade head
   ```
5. Restart backend services:
   ```bash
   docker start lims_api lims_celery_worker lims_celery_beat
   ```
6. Verify platform health: `curl -f http://localhost:8000/health`.

### 3. Verification & Acceptance Drills

- Restoration drills conducted monthly in a staging isolation environment.
- Confirm row count parity across `laboratories`, `licenses`, `subscriptions`, and `audit_logs` before sign-off.
