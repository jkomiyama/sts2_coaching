@echo off
rem Installs the AI coach for Slay the Spire 2 from this folder. Options: -Game "folder of the game" -Language jpn -Cpu
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\install_release.ps1" %*
set code=%errorlevel%
pause
exit /b %code%
