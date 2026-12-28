# SIPPAT 734 — KPP Pratama Batulicin

Aplikasi pengelolaan laporan bulanan PPAT, validasi & pemetaan otomatis kolom Excel (PMK 261/PMK.03/2016), arsip soft-copy SHA-256 untuk PKD, dan dashboard pengawasan.

## Tech Stack
- **Frontend**: SvelteKit (Svelte 5 + TypeScript), Tailwind CSS v4, Apache ECharts, TanStack Table Core
- **Backend**: FastAPI + Python 3.12, SQLAlchemy 2.0, `openpyxl`, `rapidfuzz`, Argon2id + JWT `HttpOnly` cookie
- **Database**: SQLite (default installer zero-config) atau MySQL (`phpMyAdmin` / XAMPP / Laragon)
- **Desktop Installer (Windows)**: Rust + **Tauri v2** + **PyInstaller** sidecar (`sippat734-server.exe`)

## Build Windows Installer (`.exe` & `.msi`)

### 1. Otomatis via GitHub Actions (Disarankan)
Push ke branch `main` atau jalankan manual tab **Actions → Build Windows Installer (Tauri + Sidecar) → Run workflow**.
Setelah selesai, unduh artifact **SIPPAT-734-Windows-Installer** berisi installer `.exe` (NSIS) dan `.msi`.

Untuk membuat Release otomatis, push tag versi:
```bash
git tag v1.0.0
git push origin v1.0.0
```

### 2. Build Manual di Windows
Prasyarat: Node.js 22+, Python 3.12+, Rust stable (`x86_64-pc-windows-msvc`), Visual Studio Build Tools (C++), dan `pip install -r backend/requirements.txt pyinstaller`.
```powershell
.\build-tauri-windows.ps1
```

## Konfigurasi Database setelah Install di Server Windows
Saat pertama kali dijalankan, aplikasi otomatis membuat file konfigurasi di:
`%LOCALAPPDATA%\SIPPAT734\.env`

Default menggunakan **SQLite** (langsung jalan tanpa setup database). Untuk memakai **MySQL (phpMyAdmin/XAMPP/Laragon)**:
1. Buat database `sippat734` di phpMyAdmin (`utf8mb4_unicode_ci`).
2. Edit `%LOCALAPPDATA%\SIPPAT734\.env`:
   ```env
   DATABASE_URL=mysql+pymysql://root:@127.0.0.1:3306/sippat734?charset=utf8mb4
   ```
3. Restart aplikasi SIPPAT 734.

Selama aplikasi aktif di server, pegawai lain di jaringan domain kantor tetap bisa mengakses melalui browser di `http://<IP-SERVER>:8000`.

## Menjalankan Mode Development (Lokal)
- Windows (1 klik): `setup-and-run-windows.bat`
- Backend manual: `uvicorn app.main:app --host 127.0.0.1 --port 8000`
- Frontend manual: `cd frontend && npm run dev -- --host 127.0.0.1 --port 5174`
