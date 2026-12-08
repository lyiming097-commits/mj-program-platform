#Requires -Version 5.1
#Requires -RunAsAdministrator

[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [System.Net.IPAddress]$ListenAddress,
    [Parameter(Mandatory = $true)]
    [System.Net.IPAddress]$ConnectAddress,
    [ValidateRange(1, 65535)]
    [int]$Port = 18081,
    [string]$LogPath
)

$ErrorActionPreference = 'Stop'
$transcribing = $false

function Test-DevHttp {
    param([string]$Address)

    # Use TCP directly so a Windows HTTP proxy cannot hide forwarding failures.
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $pending = $client.BeginConnect($Address, $Port, $null, $null)
        if (-not $pending.AsyncWaitHandle.WaitOne(4000)) {
            throw "TCP connection to ${Address}:$Port timed out."
        }
        $client.EndConnect($pending)
        $stream = $client.GetStream()
        $stream.ReadTimeout = 5000
        # Probe the gateway itself; optional Auth sync jobs may keep readiness at 503.
        $request = [System.Text.Encoding]::ASCII.GetBytes(
            "GET /healthz HTTP/1.1`r`nHost: ${ListenAddress}:$Port`r`nConnection: close`r`n`r`n"
        )
        $stream.Write($request, 0, $request.Length)
        $reader = New-Object System.IO.StreamReader($stream)
        $status = $reader.ReadLine()
        if ($status -notmatch '^HTTP/1\.[01] 200 ') {
            throw "Gateway health check at ${Address}:$Port returned '$status'."
        }
        Write-Output "${Address}:$Port $status"
    }
    finally {
        $client.Dispose()
    }
}

try {
    if ($LogPath) {
        Start-Transcript -Path $LogPath -Force | Out-Null
        $transcribing = $true
    }
    foreach ($address in @($ListenAddress, $ConnectAddress)) {
        if ($address.AddressFamily -ne [System.Net.Sockets.AddressFamily]::InterNetwork) {
            throw 'ListenAddress and ConnectAddress must be IPv4 addresses.'
        }
    }
    $interface = Get-NetIPAddress -IPAddress $ListenAddress.IPAddressToString `
        -AddressFamily IPv4 | Select-Object -First 1
    $profile = Get-NetConnectionProfile -InterfaceIndex $interface.InterfaceIndex
    if ($profile.NetworkCategory -ne 'Private') {
        throw 'The selected interface must already use the Private network profile.'
    }
    Test-DevHttp -Address $ConnectAddress.IPAddressToString

    Start-Service iphlpsvc
    # Updating just this mapping preserves every other portproxy entry.
    $existing = Get-ItemPropertyValue `
        -Path 'HKLM:\SYSTEM\CurrentControlSet\Services\PortProxy\v4tov4\tcp' `
        -Name "$ListenAddress/$Port" -ErrorAction SilentlyContinue
    $operation = if ($existing) { 'set' } else { 'add' }
    & netsh.exe interface portproxy $operation v4tov4 `
        "listenaddress=$ListenAddress" "listenport=$Port" `
        "connectaddress=$ConnectAddress" "connectport=$Port" protocol=tcp
    if ($LASTEXITCODE -ne 0) {
        throw "Updating portproxy failed with exit code $LASTEXITCODE."
    }

    $ruleName = "MJ-Platform-Dev-LAN-TCP-$Port"
    $ruleOptions = @{
        Direction = 'Inbound'
        Action = 'Allow'
        Enabled = 'True'
        Profile = 'Private'
        Protocol = 'TCP'
        LocalPort = $Port
        LocalAddress = $ListenAddress.IPAddressToString
        RemoteAddress = 'LocalSubnet'
        InterfaceAlias = $interface.InterfaceAlias
    }
    if (Get-NetFirewallRule -Name $ruleName -ErrorAction SilentlyContinue) {
        Set-NetFirewallRule -Name $ruleName @ruleOptions | Out-Null
    }
    else {
        New-NetFirewallRule -Name $ruleName -DisplayName $ruleName @ruleOptions | Out-Null
    }

    # Stale IP Helper state can leave a valid mapping without a TCP listener.
    $listener = $null
    for ($attempt = 0; $attempt -lt 10; $attempt++) {
        $listener = Get-NetTCPConnection -State Listen -LocalPort $Port `
            -LocalAddress $ListenAddress.IPAddressToString -ErrorAction SilentlyContinue
        if ($listener) { break }
        Start-Sleep -Milliseconds 500
    }
    if (-not $listener) {
        Write-Output 'Refreshing IP Helper to activate the configured portproxy listener.'
        Restart-Service iphlpsvc
        for ($attempt = 0; $attempt -lt 10; $attempt++) {
            $listener = Get-NetTCPConnection -State Listen -LocalPort $Port `
                -LocalAddress $ListenAddress.IPAddressToString -ErrorAction SilentlyContinue
            if ($listener) { break }
            Start-Sleep -Milliseconds 500
        }
    }
    if (-not $listener) {
        throw "Portproxy has no listener at ${ListenAddress}:$Port."
    }
    Test-DevHttp -Address $ListenAddress.IPAddressToString
    Write-Output 'LAN forwarding repaired. Firewall profiles remain unchanged.'
}
catch {
    Write-Output "LAN repair failed: $($_.Exception.Message)"
    exit 1
}
finally {
    if ($transcribing) { Stop-Transcript | Out-Null }
}
