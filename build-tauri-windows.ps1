$ErrorActionPreference = 'Stop'

Write-Host '=== Build SIPPAT 734 Windows Installer (Tauri v2 + FastAPI Sidecar) ==='
& (Join-Path $PSScriptRoot 'backend\build-sidecar.ps1')

$TauriCmd = Join-Path $PSScriptRoot 'frontend\node_modules\.bin\tauri.cmd'
if (-not (Test-Path $TauriCmd)) {
    Push-Location (Join-Path $PSScriptRoot 'frontend')
    npm ci
    Pop-Location
}

& $TauriCmd build --target x86_64-pc-windows-msvc

Write-Host ''
Write-Host 'Selesai! Installer tersedia di:'
Write-Host '  - src-tauri\target\x86_64-pc-windows-msvc\release\bundle\nsis\*.exe'
Write-Host '  - src-tauri\target\x86_64-pc-windows-msvc\release\bundle\msi\*.msi'
