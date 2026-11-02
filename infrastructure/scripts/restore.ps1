<#
.SYNOPSIS
    Restores an encrypted PostgreSQL backup for Imperium LIMS.
.PARAMETER EncryptedBackupFile
    Path to the encrypted .dump.enc backup file.
.PARAMETER TargetDb
    Database name to restore into (default: lims_db).
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)]
    [string]$EncryptedBackupFile,
    [string]$TargetDb = "lims_db"
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path $EncryptedBackupFile)) {
    throw "Backup file not found: $EncryptedBackupFile"
}

$EncryptionKey = $env:BACKUP_ENCRYPTION_KEY
if (-not $EncryptionKey) {
    $EncryptionKey = "imperium_lims_backup_encryption_passphrase_placeholder"
}

# Locate OpenSSL binary (standard system PATH or Git installation)
$OpenSsl = "openssl"
if (-not (Get-Command openssl -ErrorAction SilentlyContinue)) {
    if (Test-Path "C:\Program Files\Git\usr\bin\openssl.exe") {
        $OpenSsl = "C:\Program Files\Git\usr\bin\openssl.exe"
    } else {
        throw "OpenSSL executable not found. Please install OpenSSL or ensure Git is installed."
    }
}

$DecryptedDump = [System.IO.Path]::ChangeExtension($EncryptedBackupFile, ".temp.dump")

Write-Host ">> [Restore] Decrypting backup '$EncryptedBackupFile'..." -ForegroundColor Cyan
& $OpenSsl enc -d -aes-256-cbc -pbkdf2 -iter 100000 -in $EncryptedBackupFile -out $DecryptedDump -pass "pass:$EncryptionKey"

try {
    Write-Host ">> [Restore] Copying dump to postgres container..." -ForegroundColor Cyan
    docker compose cp $DecryptedDump postgres:/tmp/restore.dump

    Write-Host ">> [Restore] Executing pg_restore into '$TargetDb'..." -ForegroundColor Cyan
    docker compose exec -T postgres pg_restore -U postgres -d $TargetDb --clean --if-exists --no-owner --no-privileges /tmp/restore.dump
    docker compose exec -T postgres rm -f /tmp/restore.dump

    Write-Host ">> [Restore] Database successfully restored from backup." -ForegroundColor Green
} finally {
    if (Test-Path $DecryptedDump) {
        Remove-Item -Path $DecryptedDump -Force
    }
}
