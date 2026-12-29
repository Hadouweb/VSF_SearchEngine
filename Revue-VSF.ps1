param([switch]$HorsLigne, [ValidateRange(1,65535)][int]$Port = 8000)
$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    $python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    if (-not $HorsLigne) {
        & $python -B -X utf8 scripts/read_local_vsf.py
        if ($LASTEXITCODE -ne 0) { throw 'Lecture Docker impossible. La copie precedente est conservee. Utiliser -HorsLigne pour la consulter.' }
    }
    if (-not (Test-Path -LiteralPath 'data/revue/docker.json')) { throw 'Aucune copie Docker disponible.' }
    if (-not (Test-Path -LiteralPath 'data/revue/sdk/maptiler.js') -or
        -not (Test-Path -LiteralPath 'data/revue/sdk/maptiler.css')) {
        if ((Get-Command node -ErrorAction SilentlyContinue) -and
            (Test-Path -LiteralPath '../VSF_Front_Web/node_modules/@maptiler/sdk')) {
            & node scripts/build-review-map.cjs
            if ($LASTEXITCODE -ne 0) { Write-Warning 'SDK MapTiler indisponible. Plan relatif uniquement.' }
        } else { Write-Warning 'SDK MapTiler indisponible. Plan relatif uniquement.' }
    }
    $url = "http://127.0.0.1:$Port/vsf/revue"
    Write-Output $url
    $running = $false
    try {
        $running = (Invoke-WebRequest -UseBasicParsing -Uri $url -TimeoutSec 3).Content.Contains('/static/revue.js')
    } catch { }
    if ($running) {
        Write-Output 'Revue deja active. Actualiser la page.'
    } else {
        & $python -B -m uvicorn api.main:app --host 127.0.0.1 --port $Port
        if ($LASTEXITCODE -ne 0) { throw "Demarrage impossible. Verifier le port $Port." }
    }
} finally {
    Pop-Location
}
