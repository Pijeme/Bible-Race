@echo off
setlocal
cd /d "%~dp0"
echo BIBLE RACE - first-time setup (internet required for Python packages)
python --version >nul 2>&1
if errorlevel 1 (
  echo Python is missing. Install Python 3.14 and enable Add Python to PATH.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" python -m venv .venv
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
".venv\Scripts\python.exe" tools\fetch_vendor.py
if errorlevel 1 goto failed
".venv\Scripts\python.exe" tools\manage.py prepare-assets
if errorlevel 1 goto failed
".venv\Scripts\python.exe" tools\manage.py init
if errorlevel 1 goto failed
".venv\Scripts\python.exe" tools\manage.py import-questions "question bank.json"
if errorlevel 1 goto failed
".venv\Scripts\python.exe" tools\manage.py validate-assets
if errorlevel 1 goto failed
echo Setup complete. Start the game with start_game.bat.
pause
exit /b 0
:failed
echo Setup failed. Check the message above, correct the problem, and run setup.bat again.
pause
exit /b 1
