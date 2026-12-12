#requires -Version 5.1
<#
.SYNOPSIS
Route the Windows VS Code installer directly and the Codex Marketplace download via HTTP 11111.
.DESCRIPTION
Pass the config of the V2Ray 5 instance serving loopback HTTP 11119. A tagged
HTTP inbound limits the rules to that inbound. For an untagged inbound the five
exact hostnames apply to all inbounds of this instance.

status reads the on-disk settings and compares the file timestamp with the
HTTP 11119 listener's startup when its command explicitly names that file.
test validates the enable candidate with
v2ray test. stage and unstage validate and atomically replace the on-disk
config, saving a private byte-for-byte backup first. Restart or reload this
instance separately at a convenient time to activate the on-disk configuration.
#>
param(
    [ValidateSet('status','test','stage','unstage')]
    [string]$Action = 'status',
    [string]$ConfigPath,
    [string]$Binary
)

. (Join-Path $PSScriptRoot 'v2ray_11119_route_windows.ps1')

$UpdatesTag = 'vscode-marketplace-http-11111'

function Test-UpdateFields($Actual, $Expected) {
    if (!$Actual -or @($Actual.psobject.Properties).Count -ne @($Expected.psobject.Properties).Count) {
        return $false
    }
    foreach ($field in $Expected.psobject.Properties) {
        $actualField = $Actual.psobject.Properties[$field.Name]
        if (!$actualField -or
            (ConvertTo-Json -InputObject $actualField.Value -Compress -Depth 10) -cne
            (ConvertTo-Json -InputObject $field.Value -Compress -Depth 10)) { return $false }
    }
    return $true
}

function Get-UpdateListenerStatus([string]$ConfigPath) {
    $unknown = 'Runtime: unverified. Could not match the HTTP 11119 listener to this config.'
    try {
        $owner = Get-ListenerOwner @(11119)
        if (!$owner) { return $unknown }
        $listener = Get-CimInstance Win32_Process -Filter "ProcessId=$owner" -ErrorAction Stop
        if (!$listener.CreationDate -or !$listener.ExecutablePath -or
            [IO.Path]::GetFileName($listener.ExecutablePath) -ine 'v2ray.exe' -or
            !(Test-AbsoluteLauncher $listener $listener.ExecutablePath $ConfigPath)) { return $unknown }
        $written = (Get-Item -LiteralPath $ConfigPath -ErrorAction Stop).LastWriteTimeUtc
        $started = $listener.CreationDate.ToUniversalTime()
        if ((Get-ListenerOwner @(11119)) -ne $owner) { return $unknown }
        $times = 'HTTP 11119 PID {0} started {1:u}. Config last written {2:u}.' -f $owner,$started,$written
        if ($written -gt $started) {
            return "$times Disk config changed after startup. Reload pending unless applied separately. Reload when idle and verify with a download."
        }
        return "$times Verify the live route with a download."
    } catch { return $unknown }
}

function Set-UpdateRoutes($Config, [string]$Action) {
    $http = @($Config.inbounds | Where-Object {
        $_.protocol -ceq 'http' -and $_.listen -eq '127.0.0.1' -and $_.port -eq 11119
    })
    if ($http.Count -ne 1) { Stop-RouteAction 'Expected one loopback HTTP 11119 inbound.' }
    $freedom = @($Config.outbounds | Where-Object { $_.protocol -ceq 'freedom' -and $_.tag })
    if ($freedom.Count -ne 1 -or $freedom[0].proxySettings -or $freedom[0].streamSettings.sockopt.dialerProxy -or
        $freedom[0].settings.redirect -or @($Config.outbounds | Where-Object tag -CEQ $freedom[0].tag).Count -ne 1) {
        Stop-RouteAction 'Expected one uniquely tagged direct freedom outbound.'
    }
    $relay = [pscustomobject][ordered]@{tag=$UpdatesTag;protocol='http';settings=[pscustomobject]@{
        servers=@([pscustomobject][ordered]@{address='127.0.0.1';port=11111})}}
    $installer = [pscustomobject][ordered]@{type='field';domain=@(
        'full:update.code.visualstudio.com','full:vscode.download.prss.microsoft.com');outboundTag=$freedom[0].tag}
    $market = [pscustomobject][ordered]@{type='field';domain=@(
        'full:marketplace.visualstudio.com','full:openai.gallery.vsassets.io','full:openai.gallerycdn.vsassets.io');outboundTag=$UpdatesTag}
    $scope = 'all inbounds of this instance (HTTP 11119 is untagged)'
    if ($http[0].tag) {
        $installer | Add-Member NoteProperty inboundTag @($http[0].tag)
        $market | Add-Member NoteProperty inboundTag @($http[0].tag)
        $scope = 'tagged HTTP 11119 inbound'
    }
    $rules = @()
    if ($null -ne $Config.routing.rules) { $rules = @($Config.routing.rules) }
    $managed = @($Config.outbounds | Where-Object tag -CEQ $UpdatesTag)
    $directRules = @($rules | Where-Object { Test-UpdateFields $_ $installer })
    $marketRules = @($rules | Where-Object { $_.outboundTag -ceq $UpdatesTag })
    $enabled = $managed.Count -gt 0
    # V2Ray balancer selectors match outbound tag prefixes.
    foreach ($balancer in $Config.routing.balancers) {
        foreach ($prefix in $balancer.selector) {
            if ($UpdatesTag.StartsWith($prefix,[StringComparison]::Ordinal)) {
                Stop-RouteAction 'A routing balancer selects the reserved update outbound tag.'
            }
        }
    }
    if ($enabled) {
        if ($managed.Count -ne 1 -or !(Test-UpdateFields $managed[0] $relay) -or
            $directRules.Count -ne 1 -or $marketRules.Count -ne 1 -or !(Test-UpdateFields $marketRules[0] $market)) {
            Stop-RouteAction 'Managed update entries have been modified or the outbound tag is already in use.'
        }
        if ($Action -ne 'unstage' -and
            (!([object]::ReferenceEquals($rules[0],$directRules[0])) -or
             !([object]::ReferenceEquals($rules[1],$marketRules[0])))) {
            Stop-RouteAction 'Managed rules no longer have first priority. Review the rules, or unstage and stage again.'
        }
    } elseif ($directRules.Count -or (ConvertTo-Json $Config -Depth 100 -Compress).Contains('"'+$UpdatesTag+'"')) {
        Stop-RouteAction 'An existing route already owns a managed update rule or references the reserved tag.'
    }

    $change = $false
    if (!$enabled -and $Action -in 'stage','test') {
        if (!$Config.routing) { $Config | Add-Member NoteProperty routing ([pscustomobject]@{}) -Force }
        $Config.routing | Add-Member NoteProperty rules (@($installer,$market) + $rules) -Force
        $Config.outbounds = @($Config.outbounds) + @($relay)
        $change = $true
    } elseif ($enabled -and $Action -eq 'unstage') {
        $originalOutbounds = $Config.outbounds
        $originalRules = $Config.routing.rules
        $Config.routing.rules = @($rules | Where-Object {
            !([object]::ReferenceEquals($_,$directRules[0])) -and !([object]::ReferenceEquals($_,$marketRules[0]))
        })
        $Config.outbounds = @($Config.outbounds | Where-Object tag -CNE $UpdatesTag)
        if ((ConvertTo-Json $Config -Depth 100 -Compress).Contains('"'+$UpdatesTag+'"')) {
            $Config.outbounds = $originalOutbounds
            $Config.routing.rules = $originalRules
            Stop-RouteAction 'A separate setting references the update outbound. Clear that reference first.'
        }
        $change = $true
    }
    [pscustomobject]@{Enabled=$enabled; Changed=$change; Scope=$scope}
}

function Invoke-UpdateRoutes {
    if (!$ConfigPath) { Stop-RouteAction 'Specify -ConfigPath for the HTTP 11119 instance.' }
    $ConfigPath = (Get-Item -LiteralPath $ConfigPath -ErrorAction Stop).FullName
    $directory = [IO.Path]::GetDirectoryName($ConfigPath)
    if (!$Binary) { $Binary = Join-Path $directory 'v2ray.exe' }
    $mutex = [Threading.Mutex]::new($false,'Global\V2Ray-Windows-11119-Route')
    $locked = $false
    $scratch = $null
    try {
        try { $locked = $mutex.WaitOne(0) } catch [Threading.AbandonedMutexException] { $locked = $true }
        if (!$locked) { Stop-RouteAction 'Another route check or change is in progress.' }
        $original = [IO.File]::ReadAllBytes($ConfigPath)
        $config = $Utf8.GetString($original).TrimStart([char]0xfeff) | ConvertFrom-Json -ErrorAction Stop
        $result = Set-UpdateRoutes $config $Action
        $state = if ($result.Enabled) { 'enabled' } else { 'disabled' }
        if ($Action -eq 'status' -or (!$result.Changed -and $Action -ne 'test')) {
            Write-Host "On-disk update routing: $state. Scope: $($result.Scope)."
            if ($Action -eq 'status') { Write-Host (Get-UpdateListenerStatus $ConfigPath) }
            return
        }
        $Binary = (Get-Item -LiteralPath $Binary -ErrorAction Stop).FullName
        $scratch = New-PrivateDirectory $directory
        $candidate = Join-Path $scratch 'candidate.json'
        $bytes = $Utf8.GetBytes((ConvertTo-Json $config -Depth 100) + [Environment]::NewLine)
        [IO.File]::WriteAllBytes($candidate,$bytes)
        Push-Location -LiteralPath $directory
        try {
            & $Binary test -c $candidate *> $null
            if ($LASTEXITCODE -ne 0) { Stop-RouteAction 'V2Ray rejected the candidate configuration.' }
        } finally { Pop-Location }
        if ($Action -eq 'test') { Write-Host 'V2Ray validated the enable candidate.'; return }
        if (![Collections.StructuralComparisons]::StructuralEqualityComparer.Equals([IO.File]::ReadAllBytes($ConfigPath),$original)) {
            Stop-RouteAction 'The configuration changed during preflight. Run the command again.'
        }
        $backupDirectory = New-PrivateDirectory $env:LOCALAPPDATA
        [IO.File]::WriteAllBytes((Join-Path $backupDirectory 'config_vmiss.json.bak'),$original)
        Write-Host ('Private backup: %LOCALAPPDATA%\{0}\config_vmiss.json.bak' -f [IO.Path]::GetFileName($backupDirectory))
        Install-Bytes $bytes $original
        $state = if ($Action -eq 'stage') { 'enabled' } else { 'disabled' }
        Write-Host "On-disk update routing: $state. Scope: $($result.Scope)."
        Write-Host 'Saved. The new routing takes effect on the next V2Ray configuration reload.'
    } finally {
        if ($scratch) {
            [IO.File]::Delete((Join-Path $scratch 'candidate.json'))
            [IO.Directory]::Delete($scratch)
        }
        if ($locked) { $mutex.ReleaseMutex() }
        $mutex.Dispose()
    }
}

if ($MyInvocation.InvocationName -ne '.') {
    $ErrorActionPreference = 'Stop'
    try { Invoke-UpdateRoutes } catch {
        $message = $_.Exception.Message
        if (!$message.StartsWith('Route error:')) { $message = 'Update route action failed (' + $_.Exception.GetType().Name + ').' }
        [Console]::Error.WriteLine($message)
        exit 1
    }
}
