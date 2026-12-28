# Backup Harian SIPPAT 734 (Windows Task Scheduler)
param(
    [string]$BackupRoot = "C:\ppat-backup",
    [string]$RawUploadDir = "C:\ppat-data\raw_uploads",
    [string]$SqlitePath = ""
)

$ErrorActionPreference = "Stop"
$Stamp = Get-Date -Format "yyyyMMdd_HHmm"
$Target = Join-Path $BackupRoot $Stamp
New-Item -ItemType Directory -Force -Path $Target | Out-Null

# 1. Salin arsip immutable raw Excel
if (Test-Path $RawUploadDir) {
    Copy-Item -Path $RawUploadDir -Destination (Join-Path $Target "raw_uploads") -Recurse -Force
}

# 2. Backup DB (aktifkan salah satu sesuai engine kantor)
if ($SqlitePath -and (Test-Path $SqlitePath)) {
    Copy-Item -Path $SqlitePath -Destination (Join-Path $Target "sippat734.db") -Force
}
# Contoh PostgreSQL:
# pg_dump -U ppat_user -h 127.0.0.1 -F c -f (Join-Path $Target "sippat734.dump") sippat734
# Contoh MySQL:
# mysqldump -u ppat_user -p -h 127.0.0.1 sippat734 > (Join-Path $Target "sippat734.sql")

Write-Host "Backup selesai: $Target"
