param(
    [Parameter(Mandatory = $true)]
    [string]$BackupFile,
    [string]$EnvFileName = ".env.docker",
    [switch]$ConfirmRestore
)

$ErrorActionPreference = "Stop"

if (-not $ConfirmRestore) {
    throw "Restore is destructive. Re-run with -ConfirmRestore after verifying the backup file."
}

$RootDir = Resolve-Path (Join-Path $PSScriptRoot "..")
. (Join-Path $PSScriptRoot "python3-command.ps1")
$EnvFile = if ([System.IO.Path]::IsPathRooted($EnvFileName)) {
    $EnvFileName
}
else {
    Join-Path $RootDir $EnvFileName
}
$ResolvedBackupFile = Resolve-Path -LiteralPath $BackupFile
$ContainerTmp = "/tmp/auth-db-restore.dump"

if (-not (Test-Path -LiteralPath $EnvFile)) {
    throw "Env file not found: $EnvFile"
}

Push-Location $RootDir
try {
    Invoke-PlatformPython scripts/appctl.py prepare
    $GeneratedCompose = Join-Path $RootDir ".runtime/compose.apps.yaml"
    docker cp $ResolvedBackupFile "mj_auth_postgres:$ContainerTmp"
    docker compose -f (Join-Path $RootDir "compose.yaml") -f $GeneratedCompose --env-file $EnvFile exec -T auth-postgres sh -c "pg_restore -U ""`$POSTGRES_USER"" -d ""`$POSTGRES_DB"" --clean --if-exists --no-owner --no-acl $ContainerTmp"
    docker compose -f (Join-Path $RootDir "compose.yaml") -f $GeneratedCompose --env-file $EnvFile exec -T auth-postgres rm -f $ContainerTmp
    Write-Host "Auth database restored from: $ResolvedBackupFile"
}
finally {
    Pop-Location
}
