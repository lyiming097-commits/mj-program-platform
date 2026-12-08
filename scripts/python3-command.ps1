$script:PlatformPython3Command = $null

function Get-PlatformPython3Command {
    if ($script:PlatformPython3Command) {
        return $script:PlatformPython3Command
    }

    foreach ($Name in @("python3", "python")) {
        $Command = Get-Command -Name $Name -CommandType Application -ErrorAction SilentlyContinue |
            Select-Object -First 1
        if ($Command) {
            $script:PlatformPython3Command = @{
                Executable = $Command.Path
                Prefix = @()
            }
            return $script:PlatformPython3Command
        }
    }

    $Launcher = Get-Command -Name "py" -CommandType Application -ErrorAction SilentlyContinue |
        Select-Object -First 1
    if ($Launcher) {
        $script:PlatformPython3Command = @{
            Executable = $Launcher.Path
            Prefix = @("-3")
        }
        return $script:PlatformPython3Command
    }

    throw "Python 3 executable was not found in PATH (tried python3, python and py -3)"
}

function Invoke-PlatformPython {
    param(
        [Parameter(Position = 0, ValueFromRemainingArguments = $true)]
        [string[]]$PythonArguments
    )

    $Command = Get-PlatformPython3Command
    $Arguments = @($Command.Prefix) + @($PythonArguments)
    & $Command.Executable @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Python command failed with exit code $LASTEXITCODE"
    }
}
