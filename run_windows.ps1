$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    Write-Error "Windows virtual environment not found. Create it with: py -3 -m venv .venv"
}

& $python -m app.main
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}
