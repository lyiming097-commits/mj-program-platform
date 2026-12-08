param(
    [Parameter(Mandatory = $true)]
    [string]$AppId,
    [string]$EnvFileName = "server.env.docker"
)

$ErrorActionPreference = "Stop"
$RootDir = Resolve-Path (Join-Path $PSScriptRoot "..")
$EnvFile = if ([System.IO.Path]::IsPathRooted($EnvFileName)) {
    $EnvFileName
}
else {
    Join-Path $RootDir $EnvFileName
}

if (-not (Test-Path -LiteralPath $EnvFile)) {
    throw "Env file not found: $EnvFile"
}

$StageDir = $null
$BackupDir = $null
$StageComposeArgs = @()
$RollbackComposeArgs = @()
$AppServices = @()
$PreviousAppState = @{}
$IntegrationStarted = $false
$AppMutationStarted = $false
$AppStartStarted = $false
$HasPreviousRuntime = $false
$ComposeSupportsWaitTimeout = $false
$ParsedWaitTimeout = 0
$DeployLockStream = $null
$LockAcquired = $false
$MutationAuthorized = $false
$DeploymentCommitted = $false
$PythonExecutable = $null
$PythonPrefixArguments = @()

function Invoke-ComposeUpAndWait {
    param(
        [Parameter(Mandatory = $true)]
        [string[]]$ComposeArgs,
        [Parameter(Mandatory = $true)]
        [string[]]$UpArgs
    )

    $DockerArguments = @("compose") + $ComposeArgs + @("up", "--wait")
    if ($ComposeSupportsWaitTimeout) {
        $DockerArguments += @("--wait-timeout", [string]$ParsedWaitTimeout)
        $DockerArguments += $UpArgs
        & docker @DockerArguments
        if ($LASTEXITCODE -ne 0) {
            throw "Docker Compose failed while waiting for services (exit $LASTEXITCODE)"
        }
        return
    }

    $DockerArguments += $UpArgs
    $WaitJob = Start-Job -ScriptBlock {
        param([string]$WorkingDirectory, [string[]]$Arguments)
        Set-Location $WorkingDirectory
        & docker @Arguments
        [pscustomobject]@{ PlatformComposeExitCode = [int]$LASTEXITCODE }
    } -ArgumentList ([string]$RootDir), (,$DockerArguments)
    $CompletedJob = Wait-Job -Job $WaitJob -Timeout $ParsedWaitTimeout
    if (-not $CompletedJob) {
        Stop-Job -Job $WaitJob
        Receive-Job -Job $WaitJob | ForEach-Object { Write-Host ([string]$_) }
        Remove-Job -Job $WaitJob -Force
        throw "Docker Compose health wait timed out after $ParsedWaitTimeout seconds"
    }

    $JobOutput = @(Receive-Job -Job $WaitJob)
    Remove-Job -Job $WaitJob -Force
    $ExitMarker = $JobOutput | Where-Object {
        $null -ne $_.PSObject.Properties["PlatformComposeExitCode"]
    } | Select-Object -Last 1
    $JobOutput | Where-Object {
        $null -eq $_.PSObject.Properties["PlatformComposeExitCode"]
    } | ForEach-Object { Write-Host ([string]$_) }
    if (-not $ExitMarker -or [int]$ExitMarker.PlatformComposeExitCode -ne 0) {
        $ExitCode = if ($ExitMarker) { [int]$ExitMarker.PlatformComposeExitCode } else { -1 }
        throw "Docker Compose failed while waiting for services (exit $ExitCode)"
    }
}

Push-Location $RootDir
try {
    foreach ($PythonName in @("python3", "python")) {
        $PythonCommand = Get-Command -Name $PythonName -CommandType Application -ErrorAction SilentlyContinue |
            Select-Object -First 1
        if ($PythonCommand) {
            $PythonExecutable = $PythonCommand.Path
            break
        }
    }
    if (-not $PythonExecutable) {
        $PythonCommand = Get-Command -Name "py" -CommandType Application -ErrorAction SilentlyContinue |
            Select-Object -First 1
        if ($PythonCommand) {
            $PythonExecutable = $PythonCommand.Path
            $PythonPrefixArguments = @("-3")
        }
    }
    if (-not $PythonExecutable) {
        throw "Python 3 executable was not found in PATH (tried python3, python and py -3)"
    }

    $AppServices = @(& $PythonExecutable @PythonPrefixArguments scripts/appctl.py services --app $AppId)
    if ($LASTEXITCODE -ne 0) {
        throw "Unknown or invalid app: $AppId"
    }
    if (-not $AppServices) {
        throw "No services found for app: $AppId"
    }

    $RuntimeDir = Join-Path $RootDir ".runtime"
    New-Item -ItemType Directory -Path $RuntimeDir -Force | Out-Null
    $LockPath = Join-Path $RuntimeDir "platform-app-mutation.lock"
    if ($env:MJ_PLATFORM_MUTATION_LOCK_HELD -eq "1") {
        $MutationAuthorized = $true
    }
    else {
        try {
            $DeployLockStream = [System.IO.File]::Open(
                $LockPath,
                [System.IO.FileMode]::OpenOrCreate,
                [System.IO.FileAccess]::ReadWrite,
                [System.IO.FileShare]::None
            )
            $LockAcquired = $true
            $MutationAuthorized = $true
        }
        catch [System.IO.IOException] {
            throw "Another App import or deployment is already running; try again later."
        }
    }

    & $PythonExecutable @PythonPrefixArguments scripts/appctl.py secrets ensure
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to initialize app secrets"
    }

    $AppBackupDir = Join-Path (Join-Path (Join-Path $RootDir "backups") "apps") $AppId
    $StageDir = Join-Path $AppBackupDir ("app-deploy.{0}.{1}" -f $PID, [guid]::NewGuid().ToString("N"))
    $BackupDir = Join-Path $StageDir "previous"
    New-Item -ItemType Directory -Path $BackupDir -Force | Out-Null
    $WaitTimeout = if ($env:APP_DEPLOY_WAIT_TIMEOUT_SECONDS) { $env:APP_DEPLOY_WAIT_TIMEOUT_SECONDS } else { "180" }
    $ParsedWaitTimeout = 0
    if (-not [int]::TryParse($WaitTimeout, [ref]$ParsedWaitTimeout) -or $ParsedWaitTimeout -le 0) {
        throw "APP_DEPLOY_WAIT_TIMEOUT_SECONDS must be a positive integer"
    }
    $ComposeUpHelp = (docker compose up --help | Out-String)
    if ($LASTEXITCODE -ne 0) { throw "Unable to inspect Docker Compose capabilities" }
    $ComposeSupportsWaitTimeout = $ComposeUpHelp.Contains("--wait-timeout")
    if (-not $ComposeSupportsWaitTimeout) {
        Write-Warning "Docker Compose does not support --wait-timeout; a bounded PowerShell job will enforce the deployment timeout."
    }
    $IntegrationStarted = $false
    $HasPreviousRuntime = $true

    foreach ($RuntimeFile in @("apps-registry.json", "compose.apps.yaml", "nginx.conf")) {
        $SourcePath = Join-Path $RuntimeDir $RuntimeFile
        if (Test-Path -LiteralPath $SourcePath) {
            Copy-Item -LiteralPath $SourcePath -Destination (Join-Path $BackupDir $RuntimeFile)
        }
        else {
            $HasPreviousRuntime = $false
        }
    }

    & $PythonExecutable @PythonPrefixArguments scripts/appctl.py prepare --output-dir $StageDir
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to generate staged runtime configuration"
    }

    $StageCompose = Join-Path $StageDir "compose.apps.yaml"
    $StageComposeArgs = @(
        "-f", (Join-Path $RootDir "compose.yaml"),
        "-f", $StageCompose,
        "--env-file", $EnvFile
    )

    docker compose @StageComposeArgs config --quiet
    if ($LASTEXITCODE -ne 0) { throw "Staged Compose model is invalid" }
    if ($AppServices -contains "${AppId}-frontend") {
        & $PythonExecutable @PythonPrefixArguments scripts/frontend-release.py check --app $AppId --env-file $EnvFile --compose-file $StageCompose
        if ($LASTEXITCODE -ne 0) { throw "Frontend build configuration check failed" }
    }
    $ComposeModelJson = (docker compose @StageComposeArgs config --format json | Out-String)
    if ($LASTEXITCODE -ne 0) { throw "Unable to inspect staged Compose model" }
    $ComposeModel = $ComposeModelJson | ConvertFrom-Json
    foreach ($Service in $AppServices) {
        $ServiceProperty = $ComposeModel.services.PSObject.Properties[$Service]
        if (-not $ServiceProperty) { throw "Service is missing from staged Compose model: $Service" }
        $ServiceConfig = $ServiceProperty.Value
        $ConfiguredImage = [string]$ServiceConfig.image
        $HasBuild = $null -ne $ServiceConfig.build
        $PrebuildImageId = ""
        if ($HasBuild -and $ConfiguredImage) {
            $PrebuildImageId = [string](& docker image inspect --format '{{.Id}}' $ConfiguredImage 2>$null | Select-Object -First 1)
            if ($LASTEXITCODE -ne 0) { $PrebuildImageId = "" }
        }
        $ContainerId = [string](& docker compose @StageComposeArgs ps -a -q $Service 2>$null | Select-Object -First 1)
        if ($LASTEXITCODE -ne 0) {
            # Older Compose releases reject a configured service until its first container exists.
            $ContainerId = ""
        }
        $ContainerImageId = ""
        $ContainerImageRef = ""
        $WasRunning = $false
        if ($ContainerId) {
            $InspectValues = [string](& docker inspect --format '{{.Image}}|{{.Config.Image}}|{{.State.Running}}' $ContainerId)
            if ($LASTEXITCODE -ne 0) { throw "Unable to inspect existing container for $Service" }
            $InspectParts = $InspectValues -split '\|', 3
            if ($InspectParts.Count -ne 3) { throw "Unexpected container inspection result for $Service" }
            $ContainerImageId = $InspectParts[0]
            $ContainerImageRef = $InspectParts[1]
            $WasRunning = $InspectParts[2] -eq "true"
        }
        $PreviousAppState[$Service] = [pscustomobject]@{
            ContainerId = $ContainerId
            ContainerImageId = $ContainerImageId
            ContainerImageRef = $ContainerImageRef
            WasRunning = $WasRunning
            ConfiguredImage = $ConfiguredImage
            HasBuild = $HasBuild
            PrebuildImageId = $PrebuildImageId
        }
    }

    $RollbackComposeArgs = if ($HasPreviousRuntime) {
        @("-f", (Join-Path $RootDir "compose.yaml"), "-f", (Join-Path $BackupDir "compose.apps.yaml"), "--env-file", $EnvFile)
    }
    else {
        @($StageComposeArgs)
    }

    $AppMutationStarted = $true
    docker compose @StageComposeArgs build @AppServices
    if ($LASTEXITCODE -ne 0) { throw "App image build failed" }
    if ($AppId -eq "auth") {
        & $PythonExecutable @PythonPrefixArguments scripts/frontend-release.py verify-image --app auth --env-file $EnvFile --compose-file $StageCompose
        if ($LASTEXITCODE -ne 0) { throw "Auth candidate login verification failed" }
    }
    $AppStartStarted = $true
    Invoke-ComposeUpAndWait -ComposeArgs $StageComposeArgs -UpArgs (@("-d", "--no-build") + $AppServices)
    $StageNginx = Join-Path $StageDir "nginx.conf"
    docker compose @StageComposeArgs run --rm --no-deps -v "${StageNginx}:/etc/nginx/nginx.conf:ro" gateway nginx -t
    if ($LASTEXITCODE -ne 0) { throw "Generated gateway configuration is invalid" }

    $IntegrationStarted = $true
    & $PythonExecutable @PythonPrefixArguments scripts/appctl.py prepare
    if ($LASTEXITCODE -ne 0) { throw "Failed to activate runtime configuration" }
    $GeneratedCompose = Join-Path $RuntimeDir "compose.apps.yaml"
    $ComposeArgs = @(
        "-f", (Join-Path $RootDir "compose.yaml"),
        "-f", $GeneratedCompose,
        "--env-file", $EnvFile
    )
    docker compose @ComposeArgs config --quiet
    if ($LASTEXITCODE -ne 0) { throw "Active Compose model is invalid" }
    foreach ($Service in @("auth-backend", "gateway", "portal-backend")) {
        Invoke-ComposeUpAndWait -ComposeArgs $ComposeArgs -UpArgs @(
            "-d", "--no-build", "--force-recreate", $Service
        )
    }
    $AppMutationStarted = $false
    $IntegrationStarted = $false
    $DeploymentCommitted = $true
    Write-Host "App deployed: $AppId"
}
catch {
    $OriginalError = $_
    $ErrorActionPreference = "Continue"
    if ($MutationAuthorized) {
      if ($IntegrationStarted -and $HasPreviousRuntime) {
        foreach ($RuntimeFile in @("apps-registry.json", "compose.apps.yaml", "nginx.conf")) {
            Copy-Item -LiteralPath (Join-Path $BackupDir $RuntimeFile) -Destination (Join-Path $RuntimeDir $RuntimeFile) -Force
        }
      }
      elseif ($IntegrationStarted) {
        foreach ($RuntimeFile in @("apps-registry.json", "compose.apps.yaml", "nginx.conf")) {
            Remove-Item -LiteralPath (Join-Path $RuntimeDir $RuntimeFile) -Force -ErrorAction SilentlyContinue
        }
      }

      if ($AppMutationStarted) {
        Write-Warning "Restoring previous App image tags and any changed containers..."
        $RestoreServices = @()
        $StopAfterRestore = @()
        foreach ($Service in $AppServices) {
            $State = $PreviousAppState[$Service]
            if (-not $State) { continue }
            if ($State.ContainerImageId -and $State.ContainerImageRef) {
                & docker image tag $State.ContainerImageId $State.ContainerImageRef
                if ($LASTEXITCODE -ne 0) { Write-Warning "Could not restore image tag $($State.ContainerImageRef)" }
            }
            if ($State.HasBuild -and $State.PrebuildImageId -and $State.ConfiguredImage) {
                & docker image tag $State.PrebuildImageId $State.ConfiguredImage
                if ($LASTEXITCODE -ne 0) { Write-Warning "Could not restore pre-build image tag $($State.ConfiguredImage)" }
            }
            # Build/check failures must not recreate containers that are still serving traffic.
            if (-not $AppStartStarted) { continue }
            if ($State.ContainerId) {
                $RestoreServices += $Service
                if (-not $State.WasRunning) { $StopAfterRestore += $Service }
            }
            else {
                & docker compose @StageComposeArgs rm -s -f $Service *> $null
            }
        }
        if ($RestoreServices.Count -gt 0) {
            try {
                Invoke-ComposeUpAndWait -ComposeArgs $RollbackComposeArgs -UpArgs (
                    @("-d", "--no-build", "--force-recreate") + $RestoreServices
                )
            }
            catch {
                Write-Warning "Previous App containers did not become healthy during rollback: $($_.Exception.Message)"
            }
        }
        foreach ($Service in $StopAfterRestore) {
            & docker compose @RollbackComposeArgs stop $Service *> $null
        }
        foreach ($Service in $AppServices) {
            $State = $PreviousAppState[$Service]
            if ($State -and $State.HasBuild -and -not $State.PrebuildImageId -and $State.ConfiguredImage) {
                & docker image rm $State.ConfiguredImage *> $null
            }
        }
      }

      if ($IntegrationStarted -and $HasPreviousRuntime) {
        try {
            Invoke-ComposeUpAndWait -ComposeArgs $RollbackComposeArgs -UpArgs @(
                "-d", "--no-build", "--force-recreate", "auth-backend", "gateway", "portal-backend"
            )
        }
        catch {
            Write-Warning "Platform integration services did not become healthy during rollback: $($_.Exception.Message)"
        }
      }
      Write-Warning "Deployment failed; previous runtime, App images and App containers were restored where available."
      Write-Warning "Database volumes were preserved; review migrations before retrying the deployment."
    }
    throw $OriginalError
}
finally {
    try {
        try {
            if ($StageDir -and (Test-Path -LiteralPath $StageDir -ErrorAction Stop)) {
                Remove-Item -LiteralPath $StageDir -Recurse -Force -ErrorAction Stop
            }
        }
        catch {
            if (-not $DeploymentCommitted) {
                throw
            }
            $CleanupError = $_
            try {
                $CleanupWarning = "App deployed successfully, but could not remove deployment stage directory '$StageDir': $($CleanupError.Exception.Message)"
                Write-Warning $CleanupWarning -WarningAction Continue
            }
            catch {
                # Reporting a post-commit cleanup failure must not reverse the deployment result.
            }
        }
    }
    finally {
        try {
            if ($LockAcquired -and $DeployLockStream) {
                $DeployLockStream.Dispose()
                $DeployLockStream = $null
                $LockAcquired = $false
            }
        }
        finally {
            Pop-Location
        }
    }
}
