<#
.SYNOPSIS
    Performs an automated encrypted backup of the PostgreSQL database for Imperium LIMS.
.PARAMETER BackupDir
    Directory to store encrypted database backups (default: infrastructure/backups).
.PARAMETER RetentionDays
    Number of days of backups to retain before pruning (default: 7).
#>
[CmdletBinding()]
param(
    [string]$BackupDir = "infrastructure\backups",
    [int]$RetentionDays = 7
)

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$FullBackupDir = Join-Path $RepoRoot $BackupDir

if (-not (Test-Path $FullBackupDir)) {
    New-Item -ItemType Directory -Path $FullBackupDir -Force | Out-Null
}

$Timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$DumpFile = Join-Path $FullBackupDir "lims_backup_$Timestamp.dump"
$EncryptedFile = Join-Path $FullBackupDir "lims_backup_$Timestamp.dump.enc"

$EncryptionKey = $env:BACKUP_ENCRYPTION_KEY
if (-not $EncryptionKey) {
    $EncryptionKey = "imperium_lims_backup_encryption_passphrase_placeholder"
}

Write-Host ">> [Backup] Starting PostgreSQL backup for 'lims_db'..." -ForegroundColor Cyan

# 1. Execute pg_dump via Docker postgres container
docker compose exec -T postgres pg_dump -U postgres -d lims_db -F c -b -f /tmp/backup.dump
docker compose cp postgres:/tmp/backup.dump $DumpFile
docker compose exec -T postgres rm -f /tmp/backup.dump

# Locate OpenSSL binary (standard system PATH or Git installation)
$OpenSsl = "openssl"
if (-not (Get-Command openssl -ErrorAction SilentlyContinue)) {
    if (Test-Path "C:\Program Files\Git\usr\bin\openssl.exe") {
        $OpenSsl = "C:\Program Files\Git\usr\bin\openssl.exe"
    } else {
        throw "OpenSSL executable not found. Please install OpenSSL or ensure Git is installed."
    }
}

# 2. Encrypt the backup using OpenSSL AES-256-CBC with PBKDF2
Write-Host ">> [Backup] Encrypting backup with AES-256-CBC..." -ForegroundColor Cyan
& $OpenSsl enc -aes-256-cbc -salt -pbkdf2 -iter 100000 -in $DumpFile -out $EncryptedFile -pass "pass:$EncryptionKey"

# Remove unencrypted dump file
Remove-Item -Path $DumpFile -Force

Write-Host ">> [Backup] Encrypted backup created successfully: $EncryptedFile" -ForegroundColor Green

# 3. Retention policy: Prune backups older than RetentionDays
$CutoffDate = (Get-Date).AddDays(-$RetentionDays)
Get-ChildItem -Path $FullBackupDir -Filter "*.dump.enc" | Where-Object { $_.CreationTime -lt $CutoffDate } | ForEach-Object {
    Write-Host ">> [Backup] Pruning expired backup: $($_.Name)" -ForegroundColor Yellow
    Remove-Item -Path $_.FullName -Force
}

Write-Host ">> [Backup] Backup routine finished." -ForegroundColor Green
