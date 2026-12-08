param(
    [string]$EnvFileName = ".env.docker"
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
$ExampleFile = Join-Path $RootDir ".env.docker.example"
$NamedExampleFile = "$EnvFile.example"

if (-not (Test-Path -LiteralPath $EnvFile)) {
    $SourceExampleFile = if (Test-Path -LiteralPath $NamedExampleFile) { $NamedExampleFile } else { $ExampleFile }
    Copy-Item -LiteralPath $SourceExampleFile -Destination $EnvFile
    Write-Host "Created $EnvFile from $SourceExampleFile. Review non-secret deployment settings before production use."
}

Push-Location $RootDir
try {
    Invoke-PlatformPython scripts/appctl.py secrets ensure
    Invoke-PlatformPython scripts/appctl.py prepare
    $GeneratedCompose = Join-Path $RootDir ".runtime/compose.apps.yaml"
    docker compose -f (Join-Path $RootDir "compose.yaml") -f $GeneratedCompose --env-file $EnvFile up -d --build
    $portLine = Get-Content -LiteralPath $EnvFile | Where-Object { $_ -match '^GATEWAY_HTTP_PORT=' } | Select-Object -Last 1
    $port = if ($portLine) { ($portLine -split '=', 2)[1] } else { "8080" }
    if (-not $port) { $port = "8080" }
    Write-Host "mj_program is starting at: http://localhost:$port"
    Write-Host "Use 'scripts/compose.ps1 --env-file $EnvFile ps' to check service health."
}
finally {
    Pop-Location
}
