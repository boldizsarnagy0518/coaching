<#
.SYNOPSIS
    Adds the coaching-memory MCP server to Claude Desktop's config. Run it while Claude Desktop is fully closed.

.DESCRIPTION
    Claude Desktop keeps its config in memory and rewrites claude_desktop_config.json while it runs, so an
    entry added during that time is lost. This script refuses to run while Claude is running, backs up the
    config, adds or replaces only the "coaching-memory" entry (all other settings are kept) and checks the
    result. Newer Microsoft Store builds keep the file in %LOCALAPPDATA%\Claude-Data\claude_<id>\.

.EXAMPLE
    powershell -NoProfile -ExecutionPolicy Bypass -File C:\Bolditarhaza\Python\Coaching\scripts\install-mcp-config.ps1
#>
param(
    [string]$Coach = "demo-coach",
    [string]$Database = ".local\demo.sqlite3",
    # For testing on a copy; skips the running-app check.
    [string]$ConfigPath = ""
)

$ErrorActionPreference = "Stop"
if (-not $ConfigPath -and (Get-Process -Name "claude" -ErrorAction SilentlyContinue)) {
    throw "Claude Desktop is still running. Quit it from the tray icon (right click > Quit), then run this again."
}

$project = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$uv = (Get-Command uv -ErrorAction Stop).Source
$dataDir = Get-ChildItem (Join-Path $env:LOCALAPPDATA "Claude-Data") -Directory -Filter "claude_*" -ErrorAction SilentlyContinue |
    Select-Object -First 1
if ($ConfigPath) { $config = $ConfigPath }
elseif ($dataDir) { $config = Join-Path $dataDir.FullName "claude_desktop_config.json" }
else { $config = Join-Path $env:APPDATA "Claude\claude_desktop_config.json" }  # standard installer location

$data = [pscustomobject]@{}
if (Test-Path $config) {
    Copy-Item $config "$config.bak" -Force
    $raw = Get-Content $config -Raw -Encoding UTF8
    if ($raw.Trim()) { $data = $raw | ConvertFrom-Json }
}
$entry = [ordered]@{
    command = $uv
    args = @("--directory", $project, "run", "python", "manage.py", "run_mcp_server", "--coach", $Coach)
    env = [ordered]@{ COACHING_DB_PATH = (Join-Path $project $Database) }
}
if (-not $data.mcpServers) { $data | Add-Member -NotePropertyName mcpServers -NotePropertyValue ([pscustomobject]@{}) -Force }
$data.mcpServers | Add-Member -NotePropertyName "coaching-memory" -NotePropertyValue $entry -Force

New-Item -ItemType Directory -Force (Split-Path $config) | Out-Null
# UTF-8 without BOM: the app parses the file as JSON.
[System.IO.File]::WriteAllText($config, ($data | ConvertTo-Json -Depth 20), (New-Object System.Text.UTF8Encoding $false))

$check = Get-Content $config -Raw -Encoding UTF8 | ConvertFrom-Json
if (-not $check.mcpServers.'coaching-memory') { throw "The entry was not written correctly; the backup is $config.bak" }
Write-Host "coaching-memory added to $config" -ForegroundColor Green
Write-Host "Backup of the previous file: $config.bak"
Write-Host "Now start Claude Desktop."
