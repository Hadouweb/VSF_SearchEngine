$ErrorActionPreference = "Stop"

Set-Location (Split-Path $PSScriptRoot -Parent)

docker compose up -d

if ($LASTEXITCODE -ne 0) {
    throw "Docker startup failed"
}

Write-Host "Search Engine: http://127.0.0.1:8000"

& ".\.venv\Scripts\python.exe" -m uvicorn api.main:app --host 127.0.0.1 --port 8000