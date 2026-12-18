@echo off
rem Double-click to start the whole Second Brain stack (the UI opens when everything is up).
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0second-brain.ps1" start
if errorlevel 1 (pause) else (timeout /t 5 >nul)
