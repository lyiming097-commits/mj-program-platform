param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$ComposeArgs
)

$ErrorActionPreference = "Stop"
$RootDir = Resolve-Path (Join-Path $PSScriptRoot "..")
. (Join-Path $PSScriptRoot "python3-command.ps1")
$GeneratedCompose = Join-Path $RootDir ".runtime/compose.apps.yaml"

Push-Location $RootDir
try {
    Invoke-PlatformPython scripts/appctl.py prepare
    docker compose -f (Join-Path $RootDir "compose.yaml") -f $GeneratedCompose @ComposeArgs
}
finally {
    Pop-Location
}
