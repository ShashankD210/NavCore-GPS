# NavCore GPS — Install & Run Script for Windows (PowerShell)
# Usage: Right-click -> Run with PowerShell, or run from PowerShell: .\install.ps1

$ErrorActionPreference = "Stop"

$AppDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $AppDir

$HTMLFiles = @("navcore.html")
$Port = 8080

function Write-Info($msg) { Write-Host "[INFO] $msg" -ForegroundColor Cyan }
function Write-Ok($msg)   { Write-Host "[OK] $msg" -ForegroundColor Green }
function Write-Warn($msg) { Write-Host "[WARN] $msg" -ForegroundColor Yellow }
function Write-Err($msg)  { Write-Host "[ERROR] $msg" -ForegroundColor Red }

# Check required files
Write-Host ""
Write-Host "============================================" -ForegroundColor Cyan
Write-Host "  NavCore GPS - Install & Run Script" -ForegroundColor Cyan
Write-Host "============================================" -ForegroundColor Cyan
Write-Host ""

Write-Info "Checking required files..."
$Missing = 0
foreach ($f in $HTMLFiles) {
    if (Test-Path $f) {
        Write-Ok "Found: $f"
    } else {
        Write-Err "Missing: $f"
        $Missing++
    }
}
if ($Missing -gt 0) {
    Write-Err "$Missing file(s) missing. Please ensure all HTML files are present."
    Read-Host "Press Enter to exit"
    exit 1
}

# Check for Python
Write-Info "Checking for Python..."
$PythonCmd = $null
try {
    $pyVer = & python --version 2>&1
    if ($LASTEXITCODE -eq 0) {
        Write-Ok $pyVer
        $PythonCmd = "python"
    }
} catch {}

if (-not $PythonCmd) {
    try {
        $pyVer = & python3 --version 2>&1
        if ($LASTEXITCODE -eq 0) {
            Write-Ok $pyVer
            $PythonCmd = "python3"
        }
    } catch {}
    if (-not $PythonCmd) {
        Write-Warn "Python not found."
    }
}

# Check for Node.js
Write-Info "Checking for Node.js..."
$NodeCmd = $null
try {
    $nodeVer = & node --version 2>&1
    if ($LASTEXITCODE -eq 0) {
        Write-Ok "Node.js $nodeVer"
        $NodeCmd = "node"
    }
} catch {}
if (-not $NodeCmd) {
    Write-Warn "Node.js not found."
}

if (-not $PythonCmd -and -not $NodeCmd) {
    Write-Err "Neither Python nor Node.js found."
    Write-Host "  Please install one of them:" -ForegroundColor Yellow
    Write-Host "  - Python: https://www.python.org/downloads/"
    Write-Host "  - Node.js: https://nodejs.org/"
    Read-Host "Press Enter to exit"
    exit 1
}

# Check port availability
Write-Info "Checking port $Port..."
$portInUse = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($portInUse) {
    Write-Warn "Port $Port is in use. Trying 8081..."
    $Port = 8081
    $portInUse = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    if ($portInUse) {
        Write-Warn "Port $Port is in use. Trying 8082..."
        $Port = 8082
    }
}

# Start server
Write-Host ""
Write-Info "Starting HTTP server on port $Port..."
Write-Host "  - Open http://localhost:$Port/navcore.html" -ForegroundColor Green
Write-Host "  - Press Ctrl+C to stop"
Write-Host ""

if ($PythonCmd) {
    Set-Location $AppDir
    & $PythonCmd -m http.server $Port --bind 127.0.0.1
} else {
    Set-Location $AppDir
    & $NodeCmd -e "const http=require('http'),fs=require('fs'),path=require('path');const server=http.createServer((req,res)=>{let filePath='.'+(req.url==='/'?'/navcore.html':req.url);const ext=path.extname(filePath);const ct={'.html':'text/html','.js':'application/javascript','.css':'text/css','.json':'application/json','.png':'image/png','.svg':'image/svg+xml','.ico':'image/x-icon'};fs.readFile(filePath,(err,data)=>{if(err){res.writeHead(404);res.end('Not found');return}res.writeHead(200,{'Content-Type':ct[ext]||'text/plain'});res.end(data);});});server.listen($Port,'127.0.0.1',()=>{console.log('Server running at http://localhost:$Port/');});"
}

Read-Host "Press Enter to exit"
