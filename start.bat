@echo off
rem Starts the whole app at http://localhost:8000. Use "start.bat demo" for demo mode.
cd /d "%~dp0backend"
if /i "%~1"=="demo" set DEMO_DATA=1
if not exist .venv\Scripts\python.exe (
  py -3 -m venv .venv 2>nul || python -m venv .venv
)
if not exist .venv\Scripts\python.exe (
  echo Python was not found. Install it from https://www.python.org/downloads/ and run this again.
  pause
  exit /b 1
)
.venv\Scripts\python.exe -m pip install -q -r requirements.txt
.venv\Scripts\python.exe manage.py migrate -v 0
start "" http://localhost:8000
echo The app is at http://localhost:8000. Close this window to stop it.
.venv\Scripts\python.exe manage.py runserver --noreload 8000
pause
