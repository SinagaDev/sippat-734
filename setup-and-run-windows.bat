@echo off
cd /d "%~dp0"
echo === SIPPAT 734: Setup dan Jalankan Aplikasi (Windows + MySQL) ===

if not exist "%~dp0backend\.env" (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup-windows.ps1"
    if errorlevel 1 (
        echo [ERROR] Setup gagal. Periksa pesan error di atas.
        pause
        exit /b 1
    )
) else if not exist "%~dp0backend\.venv\Scripts\uvicorn.exe" (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup-windows.ps1"
    if errorlevel 1 (
        echo [ERROR] Setup gagal. Periksa pesan error di atas.
        pause
        exit /b 1
    )
) else if not exist "%~dp0frontend\node_modules" (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup-windows.ps1"
    if errorlevel 1 (
        echo [ERROR] Setup gagal. Periksa pesan error di atas.
        pause
        exit /b 1
    )
)

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start-local.ps1"
