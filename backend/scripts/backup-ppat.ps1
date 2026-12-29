# Backup Harian SIPPAT 734 (Windows Task Scheduler — XAMPP MySQL / SQLite)
param(
    [string]$BackupRoot = "C:\ppat-backup",
    [string]$DataRoot = "",
    [string]$XamppDir = "C:\xampp",
    [int]$RetainDays = 30
)

$ErrorActionPreference = "Stop"

if (-not $DataRoot) {
    $FrozenRoot = Join-Path $env:LOCALAPPDATA "SIPPAT734"
    if ($env:SIPPAT_DATA_DIR -and (Test-Path $env:SIPPAT_DATA_DIR)) {
        $DataRoot = (Resolve-Path $env:SIPPAT_DATA_DIR).Path
    } elseif (Test-Path (Join-Path $FrozenRoot ".env")) {
        $DataRoot = $FrozenRoot
    } else {
        $DataRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
    }
}

$EnvFile = Join-Path $DataRoot ".env"
$DbUrl = "auto"
$RawUploadRel = "data\raw_uploads"

if (Test-Path $EnvFile) {
    foreach ($line in Get-Content $EnvFile) {
        $trimmed = $line.Trim()
        if ($trimmed.StartsWith("DATABASE_URL=")) {
            $DbUrl = $trimmed.Substring("DATABASE_URL=".Length).Trim()
        } elseif ($trimmed.StartsWith("RAW_UPLOAD_DIR=")) {
            $RawUploadRel = $trimmed.Substring("RAW_UPLOAD_DIR=".Length).Trim()
        }
    }
}

$RawUploadDir = if ([System.IO.Path]::IsPathRooted($RawUploadRel)) {
    $RawUploadRel
} else {
    Join-Path $DataRoot $RawUploadRel
}

$Stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$Target = Join-Path $BackupRoot $Stamp
New-Item -ItemType Directory -Force -Path $Target | Out-Null
$BackedUpItems = 0

# 1. Salin arsip raw Excel
if (Test-Path $RawUploadDir) {
    Copy-Item -Path $RawUploadDir -Destination (Join-Path $Target "raw_uploads") -Recurse -Force
    $BackedUpItems++
}

# 2. Backup database MySQL (XAMPP) atau SQLite
$MysqlDump = Join-Path $XamppDir "mysql\bin\mysqldump.exe"
if (-not (Test-Path $MysqlDump)) {
    $Cmd = Get-Command mysqldump -ErrorAction SilentlyContinue
    if ($Cmd) { $MysqlDump = $Cmd.Source }
}

if (($DbUrl -eq "auto" -or $DbUrl.StartsWith("mysql")) -and (Test-Path $MysqlDump)) {
    $DbHost = "127.0.0.1"
    $DbPort = "3306"
    $DbUser = "root"
    $DbPass = ""
    $DbName = "sippat734"

    if ($DbUrl.StartsWith("mysql")) {
        $CleanUri = $DbUrl -replace "^mysql(\+pymysql)?://", "http://"
        $Uri = [System.Uri]$CleanUri
        if ($Uri.Host) { $DbHost = $Uri.Host }
        if ($Uri.Port -gt 0) { $DbPort = [string]$Uri.Port }
        $PathDb = $Uri.AbsolutePath.Trim("/")
        if ($PathDb) { $DbName = $PathDb }
        if ($Uri.UserInfo) {
            $Parts = $Uri.UserInfo.Split(":", 2)
            $DbUser = [System.Uri]::UnescapeDataString($Parts[0])
            if ($Parts.Length -gt 1) {
                $DbPass = [System.Uri]::UnescapeDataString($Parts[1])
            }
        }
    }

    $SqlOut = Join-Path $Target "$DbName.sql"
    $DumpArgs = @(
        "--single-transaction",
        "--routines",
        "--default-character-set=utf8mb4",
        "--host=$DbHost",
        "--port=$DbPort",
        "--user=$DbUser",
        "--result-file=$SqlOut",
        $DbName
    )
    $PrevPwd = $env:MYSQL_PWD
    try {
        if ($DbPass) { $env:MYSQL_PWD = $DbPass }
        & $MysqlDump @DumpArgs
        if ($LASTEXITCODE -ne 0) {
            throw "mysqldump gagal dengan kode keluar $LASTEXITCODE."
        }
        $BackedUpItems++
    } finally {
        if ($null -eq $PrevPwd) {
            Remove-Item Env:MYSQL_PWD -ErrorAction SilentlyContinue
        } else {
            $env:MYSQL_PWD = $PrevPwd
        }
    }
}

$SqliteCandidate = Join-Path $DataRoot "data\sippat734.db"
if ($DbUrl.StartsWith("sqlite:///") -and -not $DbUrl.StartsWith("sqlite:///./")) {
    $SqliteCandidate = $DbUrl.Substring("sqlite:///".Length)
}
if (Test-Path $SqliteCandidate) {
    Copy-Item -Path $SqliteCandidate -Destination (Join-Path $Target "sippat734.db") -Force
    $BackedUpItems++
}

if ($BackedUpItems -eq 0) {
    throw "Backup gagal: tidak ditemukan database MySQL/SQLite maupun folder raw_uploads di $DataRoot."
}

# 3. Rotasi backup lama
if ($RetainDays -gt 0 -and (Test-Path $BackupRoot)) {
    $Cutoff = (Get-Date).AddDays(-$RetainDays)
    Get-ChildItem -Path $BackupRoot -Directory | Where-Object { $_.CreationTime -lt $Cutoff } | Remove-Item -Recurse -Force
}

Write-Host "Backup selesai ($BackedUpItems komponen): $Target"
