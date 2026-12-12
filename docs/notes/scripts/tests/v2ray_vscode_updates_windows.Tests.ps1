# Offline with Windows PowerShell 5.1 and Pester 3+.
. (Join-Path $PSScriptRoot '..\v2ray_vscode_updates_windows.ps1')

function New-UpdateFixture {
    ConvertFrom-Json '{"inbounds":[{"listen":"127.0.0.1","protocol":"socks","port":11118},{"listen":"127.0.0.1","protocol":"http","port":11119}],"outbounds":[{"protocol":"vmess"},{"protocol":"freedom","tag":"example-direct"}],"routing":{"domainStrategy":"AsIs","rules":[{"type":"field","network":"tcp","outboundTag":"example-direct"}]}}'
}

Describe 'Exact Microsoft update routing' {
    It 'prepends five exact hostnames, preserves the default, and round trips unrelated rules' {
        $cfg = New-UpdateFixture
        $original = ConvertTo-Json $cfg -Depth 100 -Compress
        $result = Set-UpdateRoutes $cfg stage
        $result.Changed | Should Be $true
        $cfg.routing.rules.Count | Should Be 3
        ($cfg.routing.rules[0].domain -join ',') | Should Be 'full:update.code.visualstudio.com,full:vscode.download.prss.microsoft.com'
        $cfg.routing.rules[0].outboundTag | Should Be 'example-direct'
        ($cfg.routing.rules[1].domain -join ',') | Should Be 'full:marketplace.visualstudio.com,full:openai.gallery.vsassets.io,full:openai.gallerycdn.vsassets.io'
        $cfg.routing.rules[1].outboundTag | Should Be $cfg.outbounds[-1].tag
        $cfg.outbounds[-1].settings.servers[0].address | Should Be '127.0.0.1'
        $cfg.outbounds[-1].settings.servers[0].port | Should Be 11111
        $cfg.routing.rules[0].inboundTag | Should BeNullOrEmpty
        (Set-UpdateRoutes $cfg stage).Changed | Should Be $false
        (Set-UpdateRoutes $cfg unstage).Changed | Should Be $true
        (Set-UpdateRoutes $cfg unstage).Changed | Should Be $false
        (ConvertTo-Json $cfg -Depth 100 -Compress) | Should Be $original
    }
    It 'scopes an already tagged inbound and keeps the old direct and relay switch independent' {
        $cfg = New-UpdateFixture
        $cfg.inbounds[1] | Add-Member NoteProperty tag 'existing-http'
        $null = Get-RequestedConfig $cfg relay
        $null = Set-UpdateRoutes $cfg stage
        $cfg.routing.rules[0].inboundTag[0] | Should Be 'existing-http'
        $cfg.routing.rules[1].inboundTag[0] | Should Be 'existing-http'
        $null = Get-RequestedConfig $cfg direct
        (Set-UpdateRoutes $cfg status).Enabled | Should Be $true
        $null = Get-RequestedConfig $cfg relay
        $null = Set-UpdateRoutes $cfg unstage
        $cfg.outbounds[0].proxySettings.tag | Should Be $RouteTag
        $cfg.inbounds[1].tag | Should Be 'existing-http'
    }
    It 'preserves new user rules on removal and flags higher-priority additions' {
        $cfg = New-UpdateFixture
        $null = Set-UpdateRoutes $cfg stage
        $newRule = [pscustomobject]@{domain=@('full:example.invalid');outboundTag='example-direct';type='field'}
        $cfg.routing.rules = @($newRule) + $cfg.routing.rules
        { Set-UpdateRoutes $cfg status } | Should Throw 'first priority'
        $null = Set-UpdateRoutes $cfg unstage
        $cfg.routing.rules.Count | Should Be 2
        $cfg.routing.rules[0].domain[0] | Should Be 'full:example.invalid'
    }
    It 'refuses tag collisions and additional dependencies during removal' {
        $cfg = New-UpdateFixture
        $cfg.outbounds += [pscustomobject]@{tag=$UpdatesTag;protocol='blackhole'}
        { Set-UpdateRoutes $cfg stage } | Should Throw
        $cfg = New-UpdateFixture
        $null = Set-UpdateRoutes $cfg stage
        $cfg.outbounds[0] | Add-Member NoteProperty proxySettings ([pscustomobject]@{tag=$UpdatesTag})
        { Set-UpdateRoutes $cfg unstage } | Should Throw 'references the update outbound'
        $cfg.routing.rules.Count | Should Be 3
        $cfg = New-UpdateFixture
        $cfg.routing | Add-Member NoteProperty balancers @([pscustomobject]@{tag='balancer';selector=@('vscode-')})
        { Set-UpdateRoutes $cfg stage } | Should Throw 'balancer'
    }
}

Describe 'Offline update route file staging' {
    BeforeEach {
        $ConfigPath = Join-Path $TestDrive 'config_vmiss.json'
        $Binary = Join-Path $TestDrive 'validator.cmd'
        [IO.File]::WriteAllText($ConfigPath,(New-UpdateFixture | ConvertTo-Json -Depth 100))
        [IO.File]::WriteAllText($Binary,"@if not exist %3 exit /b 2`r`n@exit /b 0")
        $previousAppData = $env:LOCALAPPDATA
        $env:LOCALAPPDATA = $TestDrive
    }
    AfterEach { $env:LOCALAPPDATA = $previousAppData }
    It 'dry runs without writing, backs up original bytes once per change, and unstages on disk' {
        $original = [IO.File]::ReadAllBytes($ConfigPath)
        $Action = 'test'
        Invoke-UpdateRoutes
        [Convert]::ToBase64String([IO.File]::ReadAllBytes($ConfigPath)) | Should Be ([Convert]::ToBase64String($original))
        $Action = 'stage'
        Invoke-UpdateRoutes
        Invoke-UpdateRoutes
        $backups = @(Get-ChildItem -LiteralPath $TestDrive -Recurse -Filter '*.bak')
        $backups.Count | Should Be 1
        [Convert]::ToBase64String([IO.File]::ReadAllBytes($backups[0].FullName)) | Should Be ([Convert]::ToBase64String($original))
        $Action = 'unstage'
        Invoke-UpdateRoutes
        $cfg = Get-Content -LiteralPath $ConfigPath -Raw | ConvertFrom-Json
        (Set-UpdateRoutes $cfg status).Enabled | Should Be $false
        $cfg.routing.rules.Count | Should Be 1
    }
    It 'leaves the original bytes untouched if the validator rejects a candidate' {
        [IO.File]::WriteAllText($Binary,'@exit /b 1')
        $original = [IO.File]::ReadAllBytes($ConfigPath)
        $Action = 'stage'
        { Invoke-UpdateRoutes } | Should Throw 'V2Ray rejected'
        [Convert]::ToBase64String([IO.File]::ReadAllBytes($ConfigPath)) | Should Be ([Convert]::ToBase64String($original))
    }
    It 'preserves an external edit made during validation' {
        $before = @(Get-ChildItem -LiteralPath $TestDrive -Recurse -Filter '*.bak').Count
        [IO.File]::WriteAllText($Binary,('@echo external edit > "{0}"' -f $ConfigPath) + "`r`n@exit /b 0")
        $Action = 'stage'
        { Invoke-UpdateRoutes } | Should Throw 'changed during preflight'
        ([IO.File]::ReadAllText($ConfigPath)).Trim() | Should Be 'external edit'
        @(Get-ChildItem -LiteralPath $TestDrive -Recurse -Filter '*.bak').Count | Should Be $before
    }
}

Describe 'HTTP 11119 listener and on-disk update status' {
    BeforeEach {
        $statusFile = Join-Path $TestDrive 'my config.json'
        [IO.File]::WriteAllText($statusFile,'{}')
        $writtenUtc = [IO.File]::GetLastWriteTimeUtc($statusFile)
        $native = Join-Path $TestDrive 'v2ray.exe'
        $sample = [pscustomobject]@{
            ExecutablePath=$native
            CommandLine=('"{0}" run --config="{1}"' -f $native,$statusFile)
            CreationDate=$writtenUtc.AddHours(-1)
        }
        Mock Get-ListenerOwner { 6240 }
        Mock Get-CimInstance { $sample }
    }
    It 'reports a pending reload only for a newer file matched to the listener' {
        $status = Get-UpdateListenerStatus $statusFile
        $status | Should Match 'PID 6240 started'
        $status | Should Match 'Reload pending'
        $sample.CreationDate = $writtenUtc.AddHours(1)
        $status = Get-UpdateListenerStatus $statusFile
        $status | Should Match 'Verify the live route with a download'
        $status | Should Not Match 'Reload pending'
    }
    It 'leaves a different or ambiguously named configuration unverified' {
        foreach ($command in @(
                ('"{0}" run --config="{1}.other"' -f $native,$statusFile),
                ('"{0}" run --config="my config.json"' -f $native))) {
            $sample.CommandLine = $command
            (Get-UpdateListenerStatus $statusFile) | Should Match '^Runtime: unverified'
        }
    }
    It 'keeps on-disk status usable when process details are unavailable' {
        Mock Get-CimInstance { throw 'Access denied' }
        (Get-UpdateListenerStatus $statusFile) | Should Match '^Runtime: unverified'
    }
}
