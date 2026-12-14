[CmdletBinding()]
param(
    [string]$ConfigFile = 'E:\DeowningProduction\config\production.env',
    [ValidateRange(1, 65535)][int]$Port = 5090
)

$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$runtime = Join-Path $repo '.production-venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $runtime -PathType Leaf)) {
    throw 'The release is not installed. Run scripts/install-production.ps1 first.'
}
$config = (Resolve-Path -LiteralPath $ConfigFile).Path
$previousProduction = $env:SEEDBANK_PRODUCTION
Push-Location (Join-Path $repo 'backend')
try {
    $env:SEEDBANK_PRODUCTION = '1'
    & $runtime -E -s -u (Join-Path $repo 'backend/production.py') --config $config --port $Port
    if ($LASTEXITCODE -ne 0) { throw "Production server exited with code $LASTEXITCODE." }
}
finally {
    $env:SEEDBANK_PRODUCTION = $previousProduction
    Pop-Location
}
