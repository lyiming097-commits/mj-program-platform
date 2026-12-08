param(
    [string]$EnvFileName = ".env.docker",
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$ComposeArgs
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

Push-Location $RootDir
try {
    $GeneratedCompose = Join-Path $RootDir ".runtime/compose.apps.yaml"
    if (-not (Test-Path -LiteralPath $GeneratedCompose)) {
        Invoke-PlatformPython scripts/appctl.py prepare
    }
    if (Test-Path -LiteralPath $EnvFile) {
        docker compose -f (Join-Path $RootDir "compose.yaml") -f $GeneratedCompose --env-file $EnvFile down @ComposeArgs
    }
    else {
        docker compose -f (Join-Path $RootDir "compose.yaml") -f $GeneratedCompose down @ComposeArgs
    }
}
finally {
    Pop-Location
}
