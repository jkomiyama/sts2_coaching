@echo off
rem Takes the AI coach out of the game. This folder (the AI and its model) stays; delete it by hand if you like.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\install.ps1" -Uninstall %*
set code=%errorlevel%
pause
exit /b %code%
