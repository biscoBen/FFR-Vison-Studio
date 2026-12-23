@echo off
setlocal
set "PSModulePath="
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0Cover Duration Diagnostics.ps1" -Action Install %*
if errorlevel 1 (
  echo.
  pause
)
