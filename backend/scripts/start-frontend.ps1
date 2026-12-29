# Frontend produksi kini disajikan langsung oleh FastAPI (port 8000) agar proxy /api/v1 & akses LAN bekerja tanpa Node.js terpisah.
Write-Host "[INFO] Frontend static SPA disajikan langsung oleh server FastAPI di port 8000." -ForegroundColor Yellow
& (Join-Path $PSScriptRoot "start-backend.ps1")
