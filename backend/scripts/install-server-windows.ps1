#Requires -RunAsAdministrator
<#
.SYNOPSIS
  Konfigurasi Windows 10 PC Server untuk SIPPAT 734:
  - Buka inbound Windows Firewall TCP 8000 (hanya jaringan Domain/Private)
  - Daftarkan Scheduled Task startup otomatis agar server tetap hidup meski jendela ditutup/reboot
#>
param(
    [int]$Port = 8000,
    [string]$TaskName = "SIPPAT734-Server",
    [string]$RuleName = "SIPPAT-734-HTTP-8000",
    [string]$SidecarExe = ""
)

$ErrorActionPreference = "Stop"
$BackendDir = Resolve-Path (Join-Path $PSScriptRoot "..")
$RootDir = Split-Path -Parent $BackendDir
$StaticDir = Join-Path $RootDir "frontend\build-static"

# 1. Tentukan executable server (prioritas: SidecarExe -> Tauri installed exe -> Python venv uvicorn)
$ActionExe = ""
$ActionArgs = ""
$WorkDir = $BackendDir.Path

if ($SidecarExe -and (Test-Path $SidecarExe)) {
    $ActionExe = (Resolve-Path $SidecarExe).Path
    $WorkDir = Split-Path -Parent $ActionExe
} else {
    $InstalledCandidates = @(
        (Join-Path $env:LOCALAPPDATA "SIPPAT 734\sidecar\sippat734-server.exe"),
        (Join-Path $env:ProgramFiles "SIPPAT 734\sidecar\sippat734-server.exe"),
        (Join-Path $RootDir "src-tauri\sidecar\sippat734-server.exe")
    )
    $FoundSidecar = $InstalledCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
    if ($FoundSidecar) {
        $ActionExe = $FoundSidecar
        $WorkDir = Split-Path -Parent $FoundSidecar
    } else {
        $VenvUvicorn = Join-Path $BackendDir ".venv\Scripts\uvicorn.exe"
        if (-not (Test-Path $VenvUvicorn)) {
            throw "Tidak ditemukan sippat734-server.exe maupun $VenvUvicorn. Jalankan setup-windows.ps1 atau install aplikasi terlebih dahulu."
        }
        $ActionExe = $VenvUvicorn
        $ActionArgs = "app.main:app --host 0.0.0.0 --port $Port"
    }
}

# 2. Windows Firewall Rule (Domain & Private LAN only — tidak dibuka ke jaringan Public)
$ExistingRule = Get-NetFirewallRule -DisplayName $RuleName -ErrorAction SilentlyContinue
if ($ExistingRule) {
    Remove-NetFirewallRule -DisplayName $RuleName
}
New-NetFirewallRule `
    -DisplayName $RuleName `
    -Direction Inbound `
    -Action Allow `
    -Protocol TCP `
    -LocalPort $Port `
    -Profile Domain,Private | Out-Null
Write-Host "[OK] Firewall rule '$RuleName' aktif untuk TCP $Port (Domain/Private)." -ForegroundColor Green

# 3. Scheduled Task AtStartup (berjalan di latar belakang sebagai SYSTEM meski tidak ada user login)
$Action = if ($ActionArgs) {
    New-ScheduledTaskAction -Execute $ActionExe -Argument $ActionArgs -WorkingDirectory $WorkDir
} else {
    New-ScheduledTaskAction -Execute $ActionExe -WorkingDirectory $WorkDir
}
$Trigger = New-ScheduledTaskTrigger -AtStartup
$Settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -RestartCount 3 `
    -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit (New-TimeSpan -Days 0)
$Principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $Action `
    -Trigger $Trigger `
    -Settings $Settings `
    -Principal $Principal `
    -Force | Out-Null

Start-ScheduledTask -TaskName $TaskName
Write-Host "[OK] Scheduled Task '$TaskName' terdaftar (AtStartup, auto-restart 3x) & dijalankan." -ForegroundColor Green

$LanIps = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
    Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" } |
    Select-Object -ExpandProperty IPAddress

Write-Host ""
Write-Host "Akses server dari komputer pegawai di LAN:" -ForegroundColor Cyan
foreach ($ip in $LanIps) {
    Write-Host "  http://${ip}:${Port}"
}
Write-Host ""
Write-Host "Catatan penting produksi:" -ForegroundColor Yellow
Write-Host "1. Pastikan service MySQL XAMPP (mysql) juga di-set Automatic agar menyala sebelum aplikasi."
Write-Host "2. Jika memakai sippat734-server.exe di bawah akun SYSTEM, folder data berada di %SystemRoot%\System32\config\systemprofile\AppData\Local\SIPPAT734 atau atur env SIPPAT_DATA_DIR."
Write-Host "3. Segera ubah password awal dari data\initial-credentials.txt lalu hapus file tersebut."
