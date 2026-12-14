[CmdletBinding()]
param([ValidateRange(1, 65535)][int]$Port = 8080)

$ErrorActionPreference = 'Stop'
foreach ($name in @('DB_HOST', 'DB_PORT', 'DB_NAME', 'DB_USER', 'DB_PASSWORD', 'SEEDBANK_SESSION_KEY')) {
    if (-not [Environment]::GetEnvironmentVariable($name)) {
        throw "Set $name in the production service environment."
    }
}
if ($env:DB_NAME -in @('postgres', 'template0', 'template1', 'seedbank_dev', 'seedbank_test') -or
    $env:SEEDBANK_LOCAL_HTTP -eq '1' -or $env:SEEDBANK_SESSION_KEY.Length -lt 32) {
    throw 'Use a dedicated production database, a random signing key, and HTTPS cookies.'
}
if ($env:DB_HOST -notin @('localhost', '127.0.0.1', '::1') -and $env:DB_SSLMODE -ne 'verify-full') {
    throw 'Set DB_SSLMODE=verify-full and configure the database CA for a remote PostgreSQL host.'
}

$repo = Split-Path -Parent $PSScriptRoot
$server = Join-Path $repo '.production-venv/Scripts/waitress-serve.exe'
Push-Location (Join-Path $repo 'backend')
try {
    & $server "--listen=127.0.0.1:$Port" --call 'web:create_app'
    if ($LASTEXITCODE -ne 0) { throw "Production server exited with code $LASTEXITCODE." }
}
finally {
    Pop-Location
}
