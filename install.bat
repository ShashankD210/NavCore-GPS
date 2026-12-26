@echo off
REM NavCore GPS local development launcher
setlocal
cd /d "%~dp0"
set "PORT=8080"
if not exist "server.py" (
  echo [ERROR] server.py is missing.
  pause
  exit /b 1
)
python --version >nul 2>&1
if errorlevel 1 (
  echo [ERROR] Python 3.9+ is required. Install it from https://www.python.org/downloads/
  pause
  exit /b 1
)
python validate.py
if errorlevel 1 (
  echo [ERROR] Validation failed.
  pause
  exit /b 1
)
echo NavCore: http://localhost:%PORT%/navcore.html
echo Press Ctrl+C to stop.
set PORT=%PORT%
python server.py
pause
