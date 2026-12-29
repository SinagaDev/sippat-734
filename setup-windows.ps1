# Setup Otomatis SIPPAT 734 di Windows Lokal (MySQL / phpMyAdmin)
$ErrorActionPreference = "Stop"
$RootDir = $PSScriptRoot
$BackendDir = Join-Path $RootDir "backend"
$FrontendDir = Join-Path $RootDir "frontend"

function Fail($msg) {
    Write-Host ""
    Write-Host "[ERROR] $msg" -ForegroundColor Red
    exit 1
}

Write-Host "=====================================================" -ForegroundColor Cyan
Write-Host "  SIPPAT 734 - Setup Lokal Windows (MySQL / phpMyAdmin)" -ForegroundColor Cyan
Write-Host "=====================================================" -ForegroundColor Cyan
Write-Host ""

# 1. Cek Python & Node.js
$pythonCmd = Get-Command python -ErrorAction SilentlyContinue
if (-not $pythonCmd) {
    Fail "Python belum terinstal atau belum masuk PATH. Instal Python 3.12+ lalu centang 'Add python.exe to PATH'."
}
$nodeCmd = Get-Command node -ErrorAction SilentlyContinue
if (-not $nodeCmd) {
    Fail "Node.js belum terinstal atau belum masuk PATH. Instal Node.js LTS (20/22+)."
}
$npmCmd = Get-Command npm -ErrorAction SilentlyContinue
if (-not $npmCmd) {
    Fail "npm tidak ditemukan di PATH."
}
Write-Host "[OK] Python: $(python --version)" -ForegroundColor Green
Write-Host "[OK] Node.js: $(node --version)" -ForegroundColor Green
Write-Host ""

# 2. Input konfigurasi MySQL (Enter = pakai default XAMPP/Laragon)
Write-Host "Masukkan koneksi MySQL lokal (tekan Enter untuk nilai default):" -ForegroundColor Yellow
$dbHost = Read-Host "Host MySQL [127.0.0.1]"
if ([string]::IsNullOrWhiteSpace($dbHost)) { $dbHost = "127.0.0.1" }

$dbPort = Read-Host "Port MySQL [3306]"
if ([string]::IsNullOrWhiteSpace($dbPort)) { $dbPort = "3306" }

$dbName = Read-Host "Nama database [sippat734]"
if ([string]::IsNullOrWhiteSpace($dbName)) { $dbName = "sippat734" }

$dbUser = Read-Host "Username MySQL [root]"
if ([string]::IsNullOrWhiteSpace($dbUser)) { $dbUser = "root" }

$secPass = Read-Host "Password MySQL [kosong jika default XAMPP/Laragon]" -AsSecureString
$bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secPass)
try {
    $dbPass = [Runtime.InteropServices.Marshal]::PtrToStringAuto($bstr)
} finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
}
Write-Host ""

# 3. Buat virtualenv Python & install dependency backend
$VenvPy = Join-Path $BackendDir ".venv\Scripts\python.exe"
$VenvPip = Join-Path $BackendDir ".venv\Scripts\pip.exe"
if (-not (Test-Path $VenvPy)) {
    Write-Host "[1/5] Membuat Python virtual environment di backend\.venv ..."
    python -m venv (Join-Path $BackendDir ".venv")
    if ($LASTEXITCODE -ne 0) { Fail "Gagal membuat Python venv." }
} else {
    Write-Host "[1/5] Python venv sudah ada, melewati pembuatan ulang."
}

Write-Host "[2/5] Memasang dependency Python (FastAPI, SQLAlchemy, PyMySQL, OpenPyXL) ..."
& $VenvPy -m pip install --upgrade pip --quiet
& $VenvPip install -r (Join-Path $BackendDir "requirements.txt") --quiet
if ($LASTEXITCODE -ne 0) { Fail "Gagal memasang requirements.txt." }

# 4. Buat database MySQL otomatis + generate backend\.env yang aman (password ter-encode)
Write-Host "[3/5] Mengecek koneksi MySQL & membuat database '$dbName' jika belum ada ..."
$env:SIPPAT_DB_HOST = $dbHost
$env:SIPPAT_DB_PORT = $dbPort
$env:SIPPAT_DB_NAME = $dbName
$env:SIPPAT_DB_USER = $dbUser
$env:SIPPAT_DB_PASS = $dbPass
$env:SIPPAT_BACKEND_DIR = $BackendDir

$env:SIPPAT_FRONTEND_DIR = $FrontendDir

$pyInitScript = @'
import os, secrets, urllib.parse
from pathlib import Path
import pymysql

host = os.environ["SIPPAT_DB_HOST"]
port = int(os.environ["SIPPAT_DB_PORT"])
db_name = os.environ["SIPPAT_DB_NAME"]
user = os.environ["SIPPAT_DB_USER"]
password = os.environ["SIPPAT_DB_PASS"]
backend_dir = Path(os.environ["SIPPAT_BACKEND_DIR"])
frontend_dir = Path(os.environ["SIPPAT_FRONTEND_DIR"])

# Validasi nama DB sederhana agar aman untuk CREATE DATABASE
if not db_name.replace("_", "").isalnum():
    raise SystemExit("Nama database hanya boleh huruf, angka, dan underscore (_).")

conn = pymysql.connect(host=host, port=port, user=user, password=password, charset="utf8mb4", connect_timeout=8)
try:
    with conn.cursor() as cur:
        cur.execute(
            f"CREATE DATABASE IF NOT EXISTS `{db_name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
        )
    conn.commit()
finally:
    conn.close()

enc_user = urllib.parse.quote_plus(user)
enc_pass = urllib.parse.quote_plus(password)
auth = f"{enc_user}:{enc_pass}"
db_url = f"mysql+pymysql://{auth}@{host}:{port}/{db_name}?charset=utf8mb4"
secret = secrets.token_hex(32)
raw_dir = (backend_dir / "data" / "raw_uploads").resolve()
raw_dir.mkdir(parents=True, exist_ok=True)

env_text = "\n".join([
    "APP_ENV=production",
    f"APP_SECRET_KEY={secret}",
    "HOST=0.0.0.0",
    "PORT=8000",
    f"DATABASE_URL={db_url}",
    f"RAW_UPLOAD_DIR={raw_dir}",
    "MAX_UPLOAD_MB=25",
    "MAX_UNZIPPED_MB=120",
    "COOKIE_SECURE=false",
    "COOKIE_SAMESITE=lax",
    "JWT_EXPIRE_HOURS=10",
    "ALLOWED_ORIGINS=http://localhost:8000,http://127.0.0.1:8000",
    "SEED_DEMO_DATA=false",
    "SEED_SAMPLE_PASSWORD=",
    "",
])
(backend_dir / ".env").write_text(env_text, encoding="utf-8")
(frontend_dir / ".env").write_text("PUBLIC_API_MODE=live\nPUBLIC_API_BASE_URL=/api/v1\n", encoding="utf-8")
print(f"[OK] Database '{db_name}' siap di {host}:{port} & file .env backend/frontend tertulis.")
'@

$pyInitScript | & $VenvPy -
if ($LASTEXITCODE -ne 0) {
    Fail "Tidak bisa terhubung ke MySQL di ${dbHost}:${dbPort}. Pastikan service MySQL di XAMPP/Laragon sudah di-Start."
}

# 5. Buat tabel & seed data awal ke MySQL
Write-Host "[4/5] Membuat tabel & mengisi data simulasi awal KPP Pratama Batulicin ke MySQL ..."
Push-Location $BackendDir
try {
    & $VenvPy -c "from app.database import Base, engine, SessionLocal; from app import models; from app.seed import ensure_seed_data; Base.metadata.create_all(bind=engine); db = SessionLocal(); ensure_seed_data(db); db.close(); print('[OK] Tabel & seed MySQL siap.')"
    if ($LASTEXITCODE -ne 0) { Fail "Gagal membuat tabel/seed di MySQL." }
} finally {
    Pop-Location
}

# Bersihkan env sementara berisi password
Remove-Item Env:SIPPAT_DB_PASS -ErrorAction SilentlyContinue

if ([string]::IsNullOrWhiteSpace($dbPass)) {
    Write-Host "[PERINGATAN] Password MySQL kosong (default XAMPP). Untuk server produksi, buat user khusus (mis. sippat_app) dengan password kuat di phpMyAdmin." -ForegroundColor Yellow
}

# 6. Install dependency & build frontend static SPA (disajikan langsung oleh FastAPI di port 8000)
Write-Host "[5/5] Menyiapkan frontend SvelteKit (npm install & build-static) ..."
Push-Location $FrontendDir
try {
    npm install
    if ($LASTEXITCODE -ne 0) { Fail "Gagal menjalankan npm install di folder frontend." }
    $env:PUBLIC_API_MODE = "live"
    $env:PUBLIC_API_BASE_URL = "/api/v1"
    $env:SVELTE_ADAPTER = "static"
    npm run build
    if ($LASTEXITCODE -ne 0) { Fail "Gagal membangun frontend static SPA." }
} finally {
    Pop-Location
}

Write-Host ""
Write-Host "=====================================================" -ForegroundColor Green
Write-Host "  SETUP SELESAI!" -ForegroundColor Green
Write-Host "=====================================================" -ForegroundColor Green
Write-Host "1. Database MySQL '$dbName' sudah aktif & bisa dilihat di phpMyAdmin."
Write-Host "2. Kredensial awal acak tersimpan di: backend\data\initial-credentials.txt"
Write-Host "   (Segera ubah password semua akun di menu PKD, lalu HAPUS file tersebut.)"
Write-Host "3. Untuk produksi LAN otomatis saat boot, jalankan sebagai Administrator:"
Write-Host "   powershell -ExecutionPolicy Bypass -File .\backend\scripts\install-server-windows.ps1"
Write-Host "4. Untuk tes cepat dari browser: .\backend\scripts\start-backend.ps1 (http://localhost:8000)"
Write-Host ""
