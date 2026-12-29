param([switch]$Verifier,[switch]$Actualiser)
$ErrorActionPreference='Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    $python=Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    if ($Verifier -and $Actualiser) {throw 'Choisir -Verifier ou -Actualiser.'}
    if ($Verifier -or $Actualiser) {
        if ($Verifier) { & $python -B -X utf8 -m osm_bretagne.update --check }
        else { & $python -B -X utf8 -m osm_bretagne.update }
        if ($LASTEXITCODE -ne 0) {throw 'Echec de la verification ou de la mise a jour.'}
        return
    }
    $url='http://127.0.0.1:8017/vsf/revue'
    $running=$false
    try {
        $running=(Invoke-WebRequest -UseBasicParsing -Uri $url -TimeoutSec 3).Content.Contains('/static/revue.js')
    } catch { }
    Write-Output $url
    if (-not $running) {
        & $python -B -X utf8 -m uvicorn api.main:app --host 127.0.0.1 --port 8017
        if ($LASTEXITCODE -ne 0) {throw 'Demarrage impossible. Verifier le port 8017.'}
    }
} finally {
    Pop-Location
}
