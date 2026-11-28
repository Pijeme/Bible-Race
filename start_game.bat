@echo off
setlocal
cd /d "%~dp0"
title BIBLE RACE
if not exist ".venv\Scripts\pythonw.exe" (
  echo Run setup.bat once before starting the game.
  pause
  exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" tools\launcher.py
exit /b 0
