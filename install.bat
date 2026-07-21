@echo off
REM ============================================================
REM NavCore GPS — Install & Run Script for Windows (Batch)
REM Usage: Double-click install.bat or run from Command Prompt
REM ============================================================

setlocal enabledelayedexpansion

set "APP_DIR=%~dp0"
set "PORT=8080"

echo.
echo  ============================================
echo   NavCore GPS - Install ^& Run Script
echo  ============================================
echo.

cd /d "%APP_DIR%"

REM Check required files
echo [INFO] Checking required files...
set "MISSING=0"
if exist "%APP_DIR%navcore.html" (
    echo   [OK] Found: navcore.html
) else (
    echo   [ERROR] Missing: navcore.html
    set "MISSING=1"
)

if "!MISSING!"=="1" (
    echo.
    echo [ERROR] One or more files are missing.
    pause
    exit /b 1
)
echo.

REM Check for Python
echo [INFO] Checking for Python...
python --version >nul 2>&1
if %errorlevel% equ 0 (
    for /f "tokens=*" %%i in ('python --version 2^>^&1') do echo   [OK] %%i
    set "PYTHON_CMD=python"
    goto :check_node
)
python3 --version >nul 2>&1
if %errorlevel% equ 0 (
    for /f "tokens=*" %%i in ('python3 --version 2^>^&1') do echo   [OK] %%i
    set "PYTHON_CMD=python3"
    goto :check_node
)
echo   [WARN] Python not found.
set "PYTHON_CMD="

:check_node
REM Check for Node.js
echo [INFO] Checking for Node.js...
node --version >nul 2>&1
if %errorlevel% equ 0 (
    for /f "tokens=*" %%i in ('node --version') do echo   [OK] Node.js %%i
    set "NODE_CMD=node"
    goto :check_requirements_done
)
echo   [WARN] Node.js not found.
set "NODE_CMD="

:check_requirements_done
if "%PYTHON_CMD%"=="" if "%NODE_CMD%"=="" (
    echo.
    echo [ERROR] Neither Python nor Node.js found.
    echo   Please install one of them:
    echo   - Python: https://www.python.org/downloads/
    echo   - Node.js: https://nodejs.org/
    pause
    exit /b 1
)

REM Check if port is in use
echo.
echo [INFO] Checking port %PORT%...
netstat -ano | findstr ":8080.*LISTENING" >nul 2>&1
if %errorlevel% equ 0 (
    echo   [WARN] Port 8080 is in use. Trying 8081...
    set "PORT=8081"
    netstat -ano | findstr ":8081.*LISTENING" >nul 2>&1
    if %errorlevel% equ 0 (
        echo   [WARN] Port 8081 is in use. Trying 8082...
        set "PORT=8082"
    )
)

REM Start server
echo.
echo [INFO] Starting HTTP server on port %PORT%...
echo   - Open http://localhost:%PORT%/navcore.html
echo   - Press Ctrl+C to stop
echo.

if defined PYTHON_CMD (
    cd /d "%APP_DIR%"
    %PYTHON_CMD% -m http.server %PORT% --bind 127.0.0.1
) else (
    cd /d "%APP_DIR%"
    node -e "const http=require('http'),fs=require('fs'),path=require('path');const server=http.createServer((req,res)=>{let filePath='.'+(req.url==='/'?'/navcore.html':req.url);const ext=path.extname(filePath);const ct={'.html':'text/html','.js':'application/javascript','.css':'text/css','.json':'application/json','.png':'image/png','.svg':'image/svg+xml','.ico':'image/x-icon'};fs.readFile(filePath,(err,data)=>{if(err){res.writeHead(404);res.end('Not found');return}res.writeHead(200,{'Content-Type':ct[ext]||'text/plain'});res.end(data);});});server.listen(%PORT%,'127.0.0.1',()=>{console.log('Server running at http://localhost:%PORT%/');});"
)

pause
