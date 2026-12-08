param(
    [string]$EnvFileName = ".env.docker",
    [string]$OutputDir = "backups"
)

$ErrorActionPreference = "Stop"

$RootDir = Resolve-Path (Join-Path $PSScriptRoot "..")
. (Join-Path $PSScriptRoot "python3-command.ps1")
$EnvFile = if ([System.IO.Path]::IsPathRooted($EnvFileName)) {
    $EnvFileName
}
else {
    Join-Path $RootDir $EnvFileName
}
$BackupDir = if ([System.IO.Path]::IsPathRooted($OutputDir)) {
    $OutputDir
}
else {
    Join-Path $RootDir $OutputDir
}

if (-not (Test-Path -LiteralPath $EnvFile)) {
    throw "Env file not found: $EnvFile"
}

New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null
$Timestamp = Get-Date -Format "yyyyMMdd-HHmmss"
$BackupFile = Join-Path $BackupDir "auth-db-$Timestamp.dump"
$ContainerTmp = "/tmp/auth-db-$Timestamp.dump"

Push-Location $RootDir
try {
    Invoke-PlatformPython scripts/appctl.py prepare
    $GeneratedCompose = Join-Path $RootDir ".runtime/compose.apps.yaml"
    docker compose -f (Join-Path $RootDir "compose.yaml") -f $GeneratedCompose --env-file $EnvFile exec -T auth-postgres sh -c "pg_dump -U ""`$POSTGRES_USER"" -d ""`$POSTGRES_DB"" --format=custom --no-owner --no-acl --file=$ContainerTmp"
    docker cp "mj_auth_postgres:$ContainerTmp" $BackupFile
    docker compose -f (Join-Path $RootDir "compose.yaml") -f $GeneratedCompose --env-file $EnvFile exec -T auth-postgres rm -f $ContainerTmp
    Write-Host "Auth database backup written to: $BackupFile"
}
finally {
    Pop-Location
}
