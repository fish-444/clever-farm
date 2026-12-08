# Copies the code of homefarm A, B, C, D into this upload repository, checks it, commits.
# Data, weights and secrets are left out (see .gitignore and DATA_MANIFEST.md).
# Usage:  powershell -ExecutionPolicy Bypass -File sync_clever_farm.ps1 -Message "what changed" [-Push]
param(
    [string]$Message = "Sync code from the homefarm folders",
    [switch]$Push,
    [string]$Source = (Join-Path $env:USERPROFILE "OneDrive\작업물저장소\홈팜")
)
$ErrorActionPreference = "Stop"
$repo = $PSScriptRoot

$map = [ordered]@{
    "clever-garden\homefarm.A" = "clever-garden\homefarm.A"
    "clever-garden\homefarm B" = "clever-garden\homefarm B"
    "clever-green\homefarm.C" = "clever-green\homefarm.C"
    "clever-green\homefarm.D" = "clever-green\homefarm.D"
}
# Directory names that hold data, build output or caches (matched at any depth).
$xd = @("data", "runs", "models", "_ref", "app_data", "results", "logs", "slprj",
        "_backup_2026-11-22_before_hw_sync", "worktrees", "node_modules", ".next",
        ".venv", "venv", "__pycache__", ".pytest_cache", ".ruff_cache", ".git")
# File patterns that are secrets, local settings, databases or weights.
$xf = @(".git", ".env", ".env.local", "*.local", "farm_env.bat", "api.txt", "settings.local.json",
        "*.db", "*.db-journal", "*.db-wal", "*.pt", "*.pth", "*.onnx", "*.safetensors", "*.npz",
        "*.slxc", "*.asv", "*.autosave", "*.log", "*.tsbuildinfo")

foreach ($k in $map.Keys) {
    $from = Join-Path $Source $k
    $to = Join-Path $repo $map[$k]
    if (-not (Test-Path $from)) { throw "missing source folder: $from" }
    robocopy $from $to /MIR /NFL /NDL /NJH /NJS /NP /R:1 /W:1 /XD $xd /XF $xf | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "robocopy failed for $k (code $LASTEXITCODE)" }
}

Set-Location $repo
# git writes warnings and push progress to stderr; PowerShell 5.1 would treat that as an error.
$ErrorActionPreference = "Continue"
git add -A 2>$null
if ($LASTEXITCODE) { throw "git add failed" }
# Self-check before committing: nothing forbidden, nothing over 50 MB.
$bad = @()
[Console]::OutputEncoding = [Text.Encoding]::UTF8  # Korean file names come back unquoted
foreach ($f in (git -c core.quotepath=false diff --cached --name-only --diff-filter=AM)) {
    $name = Split-Path $f -Leaf
    if ($name -match '^\.env' -and $name -notmatch '\.example$') { $bad += "env file: $f" }
    if ($name -in @("farm_env.bat", "api.txt", "settings.local.json")) { $bad += "local secret file: $f" }
    if ($name -match '\.(pt|pth|onnx|safetensors|db)$') { $bad += "weight/db: $f" }
    if ((Get-Item -LiteralPath (Join-Path $repo $f) -ErrorAction Stop).Length -gt 50MB) { $bad += "over 50 MB: $f" }
}
if ($bad.Count) { git reset -q; $bad | ForEach-Object { Write-Host "BLOCKED $_" }; throw "nothing committed" }

if (git status --porcelain) {
    git commit -q -m $Message 2>$null
    if ($LASTEXITCODE) { throw "git commit failed" }
    Write-Host "committed: $(git log --oneline -1)"
} else { Write-Host "no changes" }
if ($Push) { git push origin main; if ($LASTEXITCODE) { throw "git push failed" } }
