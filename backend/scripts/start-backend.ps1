# Jalankan Backend FastAPI SIPPAT 734 di Windows (PowerShell)
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

if (-not (Test-Path ".\.venv\Scripts\python.exe")) {
    Write-Host "Membuat virtual environment Python..."
    python -m venv .venv
    .\.venv\Scripts\pip install --upgrade pip
    .\.venv\Scripts\pip install -r requirements.txt
}

if (-not (Test-Path ".\.env")) {
    Copy-Item ".\.env.example" ".\.env"
    Write-Host "File .env dibuat dari .env.example. Silakan sesuaikan DATABASE_URL & APP_SECRET_KEY."
}

.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000
