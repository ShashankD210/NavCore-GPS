#!/usr/bin/env bash
#
# NavCore GPS — Install & Run Script for Linux / macOS
# Usage: chmod +x install.sh && ./install.sh
#

set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HTML_FILES=("navcore.html")
PORT=8080

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

log_info() {
    echo -e "${CYAN}[INFO]${NC} $1"
}

log_ok() {
    echo -e "${GREEN}[OK]${NC} $1"
}

log_warn() {
    echo -e "${YELLOW}[WARN]${NC} $1"
}

log_err() {
    echo -e "${RED}[ERROR]${NC} $1"
}

check_files() {
    log_info "Checking required files..."
    local missing=0
    for f in "${HTML_FILES[@]}"; do
        if [ -f "$APP_DIR/$f" ]; then
            log_ok "Found: $f"
        else
            log_err "Missing: $f"
            missing=$((missing + 1))
        fi
    done
    if [ "$missing" -gt 0 ]; then
        log_err "$missing file(s) missing. Please ensure all HTML files are present."
        exit 1
    fi
}

check_requirements() {
    log_info "Checking system requirements..."
    
    # Check for Python 3
    if command -v python3 &> /dev/null; then
        PYTHON_CMD="python3"
        log_ok "Python 3 found: $(python3 --version)"
    elif command -v python &> /dev/null; then
        PYTHON_CMD="python"
        log_ok "Python found: $(python --version)"
    else
        log_warn "Python not found. Will try Node.js..."
        PYTHON_CMD=""
    fi
    
    # Check for Node.js
    if command -v node &> /dev/null; then
        NODE_CMD="node"
        log_ok "Node.js found: $(node --version)"
    else
        NODE_CMD=""
        log_warn "Node.js not found."
    fi
    
    if [ -z "$PYTHON_CMD" ] && [ -z "$NODE_CMD" ]; then
        log_err "Neither Python nor Node.js found. Please install one to run the local server."
        log_err "  Python: https://www.python.org/downloads/"
        log_err "  Node.js: https://nodejs.org/"
        exit 1
    fi
}

validate_html() {
    log_info "Running basic validation..."
    if [ -n "$PYTHON_CMD" ]; then
        if [ -f "$APP_DIR/validate.py" ]; then
            if $PYTHON_CMD "$APP_DIR/validate.py"; then
                log_ok "Validation passed"
            else
                log_warn "Validation found warnings (app may still work)"
            fi
        else
            log_warn "validate.py not found, skipping validation"
        fi
    else
        log_warn "Skipping validation (Python required)"
    fi
}

start_server() {
    log_info "Starting local HTTP server on port $PORT..."
    
    # Check if port is already in use
    if command -v lsof &> /dev/null; then
        if lsof -Pi :$PORT -sTCP:LISTEN -t >/dev/null 2>&1; then
            log_warn "Port $PORT is already in use. Trying alternative ports..."
            for p in 8081 8082 3000 5000; do
                if ! lsof -Pi :$p -sTCP:LISTEN -t >/dev/null 2>&1; then
                    PORT=$p
                    log_ok "Using port $PORT"
                    break
                fi
            done
        fi
    fi
    
    if [ -n "$PYTHON_CMD" ]; then
        log_info "Starting Python HTTP server..."
        echo "  → Open http://localhost:$PORT/navcore.html"
        echo "  → Press Ctrl+C to stop"
        echo ""
        cd "$APP_DIR"
        $PYTHON_CMD -m http.server $PORT --bind 127.0.0.1
    elif [ -n "$NODE_CMD" ]; then
        log_info "Starting Node.js HTTP server..."
        echo "  → Open http://localhost:$PORT/navcore.html"
        echo "  → Press Ctrl+C to stop"
        echo ""
        cd "$APP_DIR"
        $NODE_CMD -e "
            const http = require('http');
            const fs = require('fs');
            const path = require('path');
            const server = http.createServer((req, res) => {
                let filePath = '.' + (req.url === '/' ? '/navcore.html' : req.url);
                const ext = path.extname(filePath);
                const contentTypes = {
                    '.html': 'text/html',
                    '.js': 'application/javascript',
                    '.css': 'text/css',
                    '.json': 'application/json',
                    '.png': 'image/png',
                    '.jpg': 'image/jpeg',
                    '.svg': 'image/svg+xml',
                    '.ico': 'image/x-icon'
                };
                fs.readFile(filePath, (err, data) => {
                    if (err) {
                        res.writeHead(404);
                        res.end('Not found');
                        return;
                    }
                    res.writeHead(200, { 'Content-Type': contentTypes[ext] || 'text/plain' });
                    res.end(data);
                });
            });
            server.listen($PORT, '127.0.0.1', () => {
                console.log('Server running at http://localhost:$PORT/');
            });
        "
    fi
}

main() {
    echo ""
    echo -e "${CYAN}╔══════════════════════════════════════════╗${NC}"
    echo -e "${CYAN}║   NavCore GPS — Install & Run Script     ║${NC}"
    echo -e "${CYAN}╚══════════════════════════════════════════╝${NC}"
    echo ""
    
    check_files
    check_requirements
    validate_html
    echo ""
    start_server
}

main "$@"
