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

Default menggunakan `DATABASE_URL=auto`:
1. Otomatis mendeteksi **XAMPP MySQL** (`127.0.0.1:3306`, user `root`, tanpa password).
2. Jika `C:\xampp\mysql\bin\mysqld.exe` ada tapi belum menyala, aplikasi otomatis menjalankannya.
3. Otomatis membuat database `sippat734` (`utf8mb4_unicode_ci`), semua tabel, dan akun awal — sehingga langsung muncul di **phpMyAdmin**.
4. Jika XAMPP/MySQL tidak ditemukan atau root memakai password, otomatis fallback ke **SQLite** agar aplikasi tetap bisa dibuka (cek mode DB aktif di `http://127.0.0.1:8000/api/v1/health`).

Jika MySQL memakai user/password atau host khusus, edit `%LOCALAPPDATA%\SIPPAT734\.env`:
```env
DATABASE_URL=mysql+pymysql://user:password@127.0.0.1:3306/sippat734?charset=utf8mb4
```
lalu restart aplikasi.

Selama aplikasi aktif di server, pegawai lain di jaringan domain kantor tetap bisa mengakses melalui browser di `http://<IP-SERVER>:8000`.

## Menjalankan Mode Development (Lokal)
- Windows (1 klik): `setup-and-run-windows.bat`
- Backend manual: `uvicorn app.main:app --host 127.0.0.1 --port 8000`
- Frontend manual: `cd frontend && npm run dev -- --host 127.0.0.1 --port 5174`
