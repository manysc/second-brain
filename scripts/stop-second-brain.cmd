@echo off
rem Double-click to stop the whole Second Brain stack.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0second-brain.ps1" stop
if errorlevel 1 (pause) else (timeout /t 5 >nul)
