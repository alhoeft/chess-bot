@echo off
rem Runs sprt.ps1 without changing the PowerShell execution policy. Example: scripts\sprt.bat -TC 20+0.2
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0sprt.ps1" %*
