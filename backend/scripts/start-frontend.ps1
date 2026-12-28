# Jalankan Frontend SvelteKit SIPPAT 734 (Mode Live API) di Windows (PowerShell)
$ErrorActionPreference = "Stop"
$FrontendDir = Resolve-Path (Join-Path $PSScriptRoot "..\..\frontend")
Set-Location $FrontendDir

if (-not (Test-Path ".\.env")) {
    Set-Content -Path ".\.env" -Value "PUBLIC_API_MODE=live`nPUBLIC_API_BASE_URL=/api/v1"
}

if (-not (Test-Path ".\build\index.js")) {
    npm install
    npm run build
}

$env:HOST = "0.0.0.0"
$env:PORT = "3000"
node .\build\index.js
