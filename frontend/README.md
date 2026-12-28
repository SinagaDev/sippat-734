# SIPPAT 734 — Frontend (KPP Pratama Batulicin)

Frontend aplikasi pengelolaan, pemetaan Excel PMK 261/PMK.03/2016, dan pengawasan laporan bulanan PPAT untuk jaringan intranet **Windows** KPP Pratama Batulicin.

## Tech Stack
- **SvelteKit (Svelte 5 + TypeScript)** dengan `@sveltejs/adapter-node`
- **Tailwind CSS v4** + palet biru dan kuning (`Plus Jakarta Sans` & `IBM Plex Mono` dibundel lokal tanpa butuh internet di intranet kantor)
- **Apache ECharts** (visualisasi tren bulanan, perbandingan Nilai Pengalihan vs NJOP, distribusi lintas seksi)
- **TanStack Table (`@tanstack/table-core`)** (sorting, pencarian cepat `NOP`/`NTPN`/`No. Akta`, filter multi-dimensi, paginasi, ekspor `.xlsx` & `.csv`)
- **SheetJS (`xlsx`)** (parser `.xlsx`/`.xlsm` data-only di browser + SHA-256 checksum murni untuk mode standalone maupun pratinjau cepat)

## Menjalankan di Windows (PowerShell)

```powershell
cd frontend
npm install
npm run test:data
npm run dev
```

Buka `http://localhost:5173`.

### Build Produksi untuk Server Windows Lokal
```powershell
npm run check
npm run build
$env:PORT="3000"
$env:HOST="0.0.0.0"
node build
```
Untuk menjalankan sebagai **Windows Service**, arahkan `nssm install SIPPAT734-Frontend "C:\Program Files\nodejs\node.exe" "C:\path\to\734-ppat\frontend\build\index.js"`.

## Akun Simulasi RBAC (Mode `PUBLIC_API_MODE=mock`)
Kata sandi seluruh akun simulasi: `batulicin734`
- `pelayanan` — **Seksi Pelayanan** (Unggah Excel, uji sampel `Laporan_PPAT_200_Contoh.xlsx`, pemetaan 27 kolom `(5)`–`(31)`, deteksi PPAT baru & versioning revisi)
- `pengawasan1` — **Seksi Pengawasan I** (Terisolasi hanya untuk 3 PPAT naungan Seksi Pengawasan I)
- `pengawasan2` — **Seksi Pengawasan II** (Terisolasi hanya untuk 2 PPAT naungan Seksi Pengawasan II)
- `pengawasan3` — **Seksi Pengawasan III** (Terisolasi hanya untuk 2 PPAT naungan Seksi Pengawasan III)
- `pkd` — **Seksi PKD** (Ikhtisar seluruh seksi, unduh *raw soft copy* Excel asli, riwayat versi revisi, Master PPAT & antrean *Belum Di-assign*, manajemen seksi & akun pegawai, template pemetaan, log audit)

Saat backend FastAPI (`/api/v1`) siap dihubungkan, salin `.env.example` menjadi `.env` dan ubah `PUBLIC_API_MODE=live`.
