# NavCore GPS local development launcher
$ErrorActionPreference = "Stop"
$AppDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $AppDir
$PythonCmd = Get-Command python -ErrorAction SilentlyContinue
if (-not $PythonCmd) { $PythonCmd = Get-Command python3 -ErrorAction SilentlyContinue }
if (-not $PythonCmd) { throw "Python 3.9+ is required. Install it from https://www.python.org/downloads/" }
if (-not (Test-Path "server.py")) { throw "server.py is missing." }
& $PythonCmd.Source validate.py
if ($LASTEXITCODE -ne 0) { throw "Repository validation failed." }
$env:PORT = "8080"
Write-Host "NavCore: http://localhost:8080/navcore.html" -ForegroundColor Green
Write-Host "Press Ctrl+C to stop."
& $PythonCmd.Source server.py
