# Install or run one interactive-user scheduled task for a prepared quota event.
#requires -Version 5.1
[CmdletBinding(DefaultParameterSetName='Start')]
param(
    [Parameter(Mandatory=$true)][Alias('Event')]
    [ValidatePattern('^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$')][string]$EventId,
    [Parameter(Mandatory=$true, ParameterSetName='Start')][ValidateNotNullOrEmpty()][string[]]$Account,
    [Parameter(Mandatory=$true, ParameterSetName='Tick')][switch]$Tick
)

$ErrorActionPreference = 'Stop'
$EventId = $EventId.ToLowerInvariant()
$store = Join-Path $env:LOCALAPPDATA 'vscode-codex-account'
$helper = Join-Path $store 'start-weekly-quota-watch.ps1'
$watcher = Join-Path $store 'watch_weekly_quota.py'
$interpreter = [IO.File]::ReadAllText((Join-Path $store 'python-path')).Trim()
foreach ($file in @($interpreter, $watcher, $helper)) {
    if (![IO.File]::Exists($file)) { throw 'Run the vscodex installer before starting the weekly quota watch.' }
}

$userId = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
$taskName = "vscodex-weekly-quota-$userId-$EventId"
$marker = 'vscodex weekly quota watcher v1'
$shellExe = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
$shellArgs = '-NoLogo -NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File "' +
             $helper + '" -Event ' + $EventId + ' -Tick'

function Read-EventTask($folder) {
    try {
        $task = $folder.GetTask($taskName)
    } catch {
        # PowerShell can wrap the COM error in a MethodInvocationException.
        if ($_.Exception.GetBaseException().HResult -eq -2147024894) { return $null }
        throw
    }
    $definition = $task.Definition
    $principal = $definition.Principal.UserId
    if ($principal -and $principal -notlike 'S-1-*') {
        $principal = [Security.Principal.NTAccount]::new($principal).Translate(
            [Security.Principal.SecurityIdentifier]).Value
    }
    $actions = $definition.Actions
    if ($definition.RegistrationInfo.Description -cne $marker -or $principal -ne $userId -or
        $definition.Principal.LogonType -ne 3 -or $definition.Principal.RunLevel -ne 0 -or
        $actions.Count -ne 1 -or $actions.Item(1).Type -ne 0 -or
        $actions.Item(1).Path -ne $shellExe -or $actions.Item(1).Arguments -cne $shellArgs) {
        throw 'A different scheduled task occupies this event name. Its definition has been preserved.'
    }
    return ,$task
}

if (!$Tick) {
    $prepare = @('-I', '-B', $watcher, '--event', $EventId, '--prepare')
    foreach ($email in $Account) { $prepare += @('--account', $email) }
    & $interpreter @prepare
    if ($LASTEXITCODE -ne 0) { throw 'The local quota watch could not be prepared.' }
}

try {
    $scheduler = New-Object -ComObject 'Schedule.Service'
    $scheduler.Connect()
    $folder = $scheduler.GetFolder('\')
    $task = Read-EventTask $folder
} catch {
    throw "Cannot open the current user's weekly quota task: $($_.Exception.GetBaseException().Message)"
}

if ($Tick) {
    if (!$task) { exit 0 }
    & $interpreter -I -B $watcher --event $EventId --once
    $result = $LASTEXITCODE
    if ($result -in @(0, 20) -and (Read-EventTask $folder)) {
        $folder.DeleteTask($taskName, 0)
    }
    exit $result
}

if (!$task) {
    $definition = $scheduler.NewTask(0)
    $definition.RegistrationInfo.Description = $marker
    $definition.Principal.UserId = $userId
    $definition.Principal.LogonType = 3  # TASK_LOGON_INTERACTIVE_TOKEN
    $definition.Principal.RunLevel = 0   # TASK_RUNLEVEL_LUA
    $definition.Settings.StartWhenAvailable = $true
    $definition.Settings.DisallowStartIfOnBatteries = $false
    $definition.Settings.StopIfGoingOnBatteries = $false
    $definition.Settings.MultipleInstances = 2  # TASK_INSTANCES_IGNORE_NEW
    $definition.Settings.ExecutionTimeLimit = 'PT0S'
    $periodic = $definition.Triggers.Create(1)  # TASK_TRIGGER_TIME
    $periodic.StartBoundary = (Get-Date).AddMinutes(2).ToString('yyyy-MM-ddTHH:mm:ss')
    $periodic.Repetition.Interval = 'PT2M'
    $logon = $definition.Triggers.Create(9)  # TASK_TRIGGER_LOGON
    $logon.UserId = $userId
    $action = $definition.Actions.Create(0)
    $action.Path = $shellExe
    $action.Arguments = $shellArgs
    try {
        # TASK_CREATE refuses an existing task, including one created in this race.
        $task = $folder.RegisterTaskDefinition($taskName, $definition, 2, $userId, $null, 3, $null)
    } catch {
        if ($_.Exception.GetBaseException().HResult -ne -2147024713) { throw }
        $task = Read-EventTask $folder
    }
}
[void]$task.Run($null)
Write-Output "Weekly quota watch scheduled for event $EventId."
