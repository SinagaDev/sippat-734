# Menjalankan Backend FastAPI + Frontend SvelteKit secara bersamaan di Windows Lokal
$ErrorActionPreference = "Stop"
$RootDir = $PSScriptRoot
$BackendDir = Join-Path $RootDir "backend"
$FrontendDir = Join-Path $RootDir "frontend"
$UvicornExe = Join-Path $BackendDir ".venv\Scripts\uvicorn.exe"

if (-not (Test-Path $UvicornExe) -or -not (Test-Path (Join-Path $BackendDir ".env"))) {
    Write-Host "[INFO] Aplikasi belum di-setup. Jalankan setup-windows.bat terlebih dahulu." -ForegroundColor Yellow
    exit 1
}

Write-Host "Menjalankan Backend FastAPI (http://127.0.0.1:8000) ..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$BackendDir'; & '$UvicornExe' app.main:app --host 127.0.0.1 --port 8000 --reload"

Write-Host "Menjalankan Frontend SvelteKit (http://localhost:5173) ..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$FrontendDir'; npm run dev -- --host localhost --port 5173"

Start-Sleep -Seconds 4
Start-Process "http://localhost:5173"
Write-Host "Selesai. Tutup kedua jendela PowerShell yang terbuka untuk menghentikan aplikasi." -ForegroundColor Green
