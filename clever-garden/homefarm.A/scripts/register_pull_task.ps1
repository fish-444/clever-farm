# Register the Windows scheduled task "HomefarmPull" (photos, scans and logs from the Pi).
# Run by the owner, by hand, once (Claude Code never registers it):
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\register_pull_task.ps1
# Times come from config/config.json `transfer.pull_times`. The task runs only while this
# user is logged on. Running this again replaces the task (e.g. after changing the times).
# Remove it with:  Unregister-ScheduledTask -TaskName HomefarmPull
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$configPath = Join-Path $root "config\config.json"
$config = Get-Content -Raw -Encoding UTF8 $configPath | ConvertFrom-Json
$times = @($config.transfer.pull_times)
if ($times.Count -eq 0) { throw "transfer.pull_times is empty in $configPath" }

$script = Join-Path $PSScriptRoot "pull_task.ps1"
$action = New-ScheduledTaskAction -Execute "powershell.exe" `
    -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$script`"" `
    -WorkingDirectory $root
$triggers = $times | ForEach-Object { New-ScheduledTaskTrigger -Daily -At $_ }
$user = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
# StartWhenAvailable: a pull missed while the PC was off runs at the next chance.
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 30)

Register-ScheduledTask -TaskName "HomefarmPull" -Action $action -Trigger $triggers `
    -Principal $principal -Settings $settings -Force `
    -Description "Homefarm: pull new photos, scans and logs from the Pi (read-only there)" | Out-Null
Write-Output "Registered HomefarmPull at: $($times -join ', ')"
