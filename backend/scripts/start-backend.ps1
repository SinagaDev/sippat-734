# Jalankan Server Terpadu SIPPAT 734 (FastAPI + Frontend Static SPA) di Windows Port 8000
param(
    [string]$BindHost = "0.0.0.0",
    [int]$Port = 8000
)

$ErrorActionPreference = "Stop"
$BackendDir = Resolve-Path (Join-Path $PSScriptRoot "..")
$RootDir = Split-Path -Parent $BackendDir
$FrontendDir = Join-Path $RootDir "frontend"
$StaticDir = Join-Path $FrontendDir "build-static"

Set-Location $BackendDir

if (-not (Test-Path ".\.venv\Scripts\python.exe")) {
    Write-Host "Membuat virtual environment Python..."
    python -m venv .venv
    .\.venv\Scripts\pip install --upgrade pip
    .\.venv\Scripts\pip install -r requirements.txt
}

if (-not (Test-Path ".\.env")) {
    Copy-Item ".\.env.example" ".\.env"
    Write-Host "File .env dibuat dari .env.example. Sesuaikan DATABASE_URL & APP_SECRET_KEY sebelum produksi."
}

if (-not (Test-Path (Join-Path $StaticDir "index.html")) -and (Test-Path (Join-Path $FrontendDir "package.json"))) {
    Write-Host "Membangun frontend static SPA (build-static)..."
    Push-Location $FrontendDir
    try {
        if (-not (Test-Path "node_modules")) { npm ci }
        $env:PUBLIC_API_MODE = "live"
        $env:PUBLIC_API_BASE_URL = "/api/v1"
        $env:SVELTE_ADAPTER = "static"
        npm run build
    } finally {
        Pop-Location
    }
}

if (Test-Path (Join-Path $StaticDir "index.html")) {
    $env:STATIC_DIR = $StaticDir
}

Write-Host "Menjalankan SIPPAT 734 di http://${BindHost}:${Port} (akses LAN: http://<IP-SERVER>:${Port})" -ForegroundColor Cyan
.\.venv\Scripts\uvicorn.exe app.main:app --host $BindHost --port $Port
