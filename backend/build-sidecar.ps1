$ErrorActionPreference = 'Stop'

$Root = Split-Path -Parent $PSScriptRoot
$Frontend = Join-Path $Root 'frontend'
$Backend = Join-Path $Root 'backend'
$SidecarDist = Join-Path $Backend 'build\pyi-dist'
$SidecarDir = Join-Path $Root 'src-tauri\sidecar'
$OutExe = 'sippat734-server.exe'

Write-Host '[1/3] Build frontend static SPA...'
Push-Location $Frontend
try {
    $env:PUBLIC_API_MODE = 'live'
    $env:PUBLIC_API_BASE_URL = '/api/v1'
    $env:SVELTE_ADAPTER = 'static'
    if (-not (Test-Path 'node_modules')) {
        npm ci
    }
    npm run build
} finally {
    Pop-Location
}

Write-Host '[2/3] Compile FastAPI + static SPA sidecar with PyInstaller (--onedir)...'
if (Test-Path $SidecarDist) { Remove-Item -Recurse -Force $SidecarDist }
if (Test-Path $SidecarDir) { Remove-Item -Recurse -Force $SidecarDir }
New-Item -ItemType Directory -Force -Path $SidecarDist | Out-Null
$StaticDist = Join-Path $Frontend 'build-static'
if (-not (Test-Path (Join-Path $StaticDist 'index.html'))) {
    throw "Static frontend output not found at $StaticDist"
}

Push-Location $Backend
try {
    $Python = if (Test-Path '.venv\Scripts\python.exe') { '.venv\Scripts\python.exe' } else { 'python' }
    & $Python -m PyInstaller `
        --noconfirm `
        --clean `
        --onedir `
        --noconsole `
        --name "sippat734-server" `
        --distpath $SidecarDist `
        --workpath (Join-Path $Backend 'build\pyi-work') `
        --specpath (Join-Path $Backend 'build\pyi-spec') `
        --add-data "$StaticDist;static_web" `
        --hidden-import uvicorn.logging `
        --hidden-import uvicorn.loops.asyncio `
        --hidden-import uvicorn.protocols.http.h11_impl `
        --hidden-import uvicorn.lifespan.on `
        --hidden-import h11 `
        --hidden-import multipart `
        --hidden-import python_multipart `
        --hidden-import sqlalchemy.dialects.sqlite `
        --hidden-import sqlalchemy.dialects.mysql `
        --hidden-import sqlalchemy.dialects.mysql.pymysql `
        --hidden-import pymysql `
        --hidden-import cryptography `
        --hidden-import argon2 `
        --hidden-import argon2.low_level `
        --hidden-import _argon2_cffi_bindings `
        --hidden-import cffi `
        --hidden-import rapidfuzz `
        --hidden-import openpyxl `
        --collect-all _argon2_cffi_bindings `
        --collect-all cryptography `
        --collect-submodules argon2 `
        --collect-submodules rapidfuzz `
        --collect-submodules pymysql `
        --collect-submodules h11 `
        server_entry.py
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed with exit code $LASTEXITCODE" }
} finally {
    Pop-Location
}

Move-Item -Path (Join-Path $SidecarDist 'sippat734-server') -Destination $SidecarDir
Write-Host "[3/3] Sidecar ready: $(Join-Path $SidecarDir $OutExe)"
