@echo off
rem Fetches a newer model of the AI if there is one. The game can stay open: the coach uses the new model from its next start.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\fetch_model.ps1" %*
set code=%errorlevel%
pause
exit /b %code%
