# Run one pull of photos, scans and logs from the Pi. Started by the scheduled task "HomefarmPull"
# (see scripts\register_pull_task.ps1) or by hand:
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\pull_task.ps1
# Exit code = exit code of pc.pull_photos (0 ok, 1 some files failed, 2 Pi unreachable,
# 3 remote folder not found, 4 config error).
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
. "$env:LOCALAPPDATA\venvs\homefarm\Scripts\Activate.ps1"
python -m pc.pull_photos --config config/config.json
exit $LASTEXITCODE
