# SIPPAT 734 — Backend (FastAPI + Python)

Backend REST API untuk Aplikasi Pengelolaan & Analitik Laporan PPAT KPP Pratama Batulicin, dirancang untuk deployment server **Windows** lokal (kompatibel PostgreSQL, MySQL, dan SQLite untuk pengujian cepat).

## Menjalankan di Windows (PowerShell)

```powershell
cd backend
.\scripts\start-backend.ps1
```

Server berjalan di `http://127.0.0.1:8000` (Swagger docs di `/docs` saat `APP_ENV != production`).

Untuk menghubungkan ke **PostgreSQL** atau **MySQL** yang sudah terpasang di Windows:
1. Pasang driver yang sesuai di `.venv`:
   - PostgreSQL: `.\.venv\Scripts\pip install "psycopg[binary]"`
   - MySQL: `.\.venv\Scripts\pip install pymysql`
2. Atur `DATABASE_URL` dan `RAW_UPLOAD_DIR` (mis. `C:\ppat-data\raw_uploads`) di `backend\.env`.
3. Jalankan backend — tabel & seed awal dibuat otomatis saat startup pertama.

## Menjalankan Pengujian Otomatis (`pytest`)

```powershell
cd backend
.\.venv\Scripts\pytest -v
```
