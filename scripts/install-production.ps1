[CmdletBinding()]
param(
    [string]$DatabaseHost = 'localhost',
    [ValidateRange(1, 65535)][int]$DatabasePort = 5432,
    [ValidatePattern('^[a-z][a-z0-9_]{0,62}$')][string]$Database = 'seedbank_prod',
    [ValidatePattern('^[a-z][a-z0-9_]{0,62}$')][string]$OwnerRole = 'seedbank_prod_owner',
    [ValidatePattern('^[a-z][a-z0-9_]{0,62}$')][string]$AppRole = 'seedbank_prod_app',
    [ValidatePattern('^[a-z][a-z0-9_]{0,62}$')][string]$Provisioner,
    [switch]$BuildOnly
)

$ErrorActionPreference = 'Stop'
if ($Database -in @('postgres', 'template0', 'template1', 'seedbank_dev', 'seedbank_test') -or
    $OwnerRole -eq $AppRole) {
    throw 'Select a separate production database and distinct owner and application roles.'
}

function Invoke-Checked([string]$Program, [string[]]$Arguments) {
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Program failed with exit code $LASTEXITCODE." }
}

$repo = Split-Path -Parent $PSScriptRoot
$connection = @('-X', '-h', $DatabaseHost, '-p', "$DatabasePort", '-v', 'ON_ERROR_STOP=1')
$variables = @('-v', "target_db=$Database", '-v', "owner_role=$OwnerRole", '-v', "app_role=$AppRole")
$venv = Join-Path $repo '.production-venv'
$runtime = Join-Path $venv 'Scripts/python.exe'

Push-Location $repo
try {
    if ($BuildOnly -and $Provisioner) { throw '-BuildOnly cannot be combined with -Provisioner.' }
    $programs = @('python', 'npm.cmd')
    if (-not $BuildOnly) { $programs += 'psql' }
    foreach ($program in $programs) {
        Get-Command $program -ErrorAction Stop | Out-Null
    }
    if (-not (Test-Path -LiteralPath $runtime)) {
        Invoke-Checked python @('-m', 'venv', $venv)
    }
    Invoke-Checked $runtime @('-m', 'pip', 'install', '-r', 'backend/requirements-production.txt')
    Invoke-Checked npm.cmd @('ci')
    Invoke-Checked npm.cmd @('run', 'build')
    if ($BuildOnly) {
        Write-Host 'Release dependencies and assets built. No database commands were run.'
        return
    }

    if ($Provisioner) {
        Invoke-Checked psql ($connection + $variables + @('-U', $Provisioner, '-d', 'postgres',
            '-f', 'database/provision_production.sql'))
        Invoke-Checked psql ($connection + @('-U', $Provisioner, '-d', $Database,
            '-c', 'CREATE EXTENSION IF NOT EXISTS postgis'))
    }
    Invoke-Checked psql ($connection + $variables + @('-U', $OwnerRole, '-d', $Database,
        '-f', 'database/install_production.sql'))
    Write-Host "Installed into $Database on ${DatabaseHost}:$DatabasePort. No sample data was loaded."
    Write-Host "Create the external production.env, then run scripts/start-production.ps1. See docs/deployment.md."
}
finally {
    Pop-Location
}
