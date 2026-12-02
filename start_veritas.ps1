$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path

if (-not (Test-Path "$Root\frontend\dist\index.html")) {
    Write-Host "[VeritasMCP] Building Vue 3 + TailwindCSS frontend..."
    Push-Location "$Root\frontend"
    npm install
    npm run build
    Pop-Location
}

Write-Host "[VeritasMCP] Launching FastAPI + MCP JSON-RPC 2.0 Server on http://127.0.0.1:8091 ..."
Set-Location "$Root\backend"
python -m uvicorn app.main:app --host 127.0.0.1 --port 8091
