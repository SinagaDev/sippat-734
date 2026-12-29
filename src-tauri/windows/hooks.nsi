; Automatically stop running SIPPAT 734 app and FastAPI sidecar before in-place upgrade.
; Does NOT stop mysqld.exe and does NOT touch %LOCALAPPDATA%\SIPPAT734 data or .env.
!macro NSIS_HOOK_PREINSTALL
  nsExec::Exec 'taskkill /F /IM sippat-734.exe'
  Pop $0
  nsExec::Exec 'taskkill /F /IM sippat734-server.exe'
  Pop $0
  Sleep 800
!macroend
