<#
.SYNOPSIS
    One-command start/stop of the local Second Brain stack (Windows PowerShell 5.1+).

    Actions: start, stop, status, shortcuts. See README.md, "One-click start/stop (Windows)".

.EXAMPLE
    powershell -NoProfile -ExecutionPolicy Bypass -File scripts\second-brain.ps1 start
#>
[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [ValidateSet('start', 'stop', 'status', 'shortcuts')]
    [string]$Action = 'status'
)

# Continue, not Stop: in 5.1 a native tool writing to stderr (docker, node) would otherwise throw.
$ErrorActionPreference = 'Continue'

$Root = Split-Path -Parent $PSScriptRoot
$Backend = Join-Path $Root 'backend'
$Python = Join-Path $Backend '.venv\Scripts\python.exe'
$ComposeFile = Join-Path $Root 'docker-compose.yml'
$LogDir = Join-Path $Root '.run\logs'
$UiUrl = 'http://127.0.0.1:3000'

$Apps = [ordered]@{
    frontend = @{ Port = 3000; Match = '*node_modules\next\*'; Url = $UiUrl }
    backend  = @{ Port = 8000; Match = '*uvicorn*app.main:app*'; Url = 'http://127.0.0.1:8000/docs' }
    mcp      = @{ Port = 0; Match = '*app.presentation.mcp*'; Url = '' }
}

function Write-Step([string]$Text) { Write-Host "==> $Text" -ForegroundColor Cyan }
function Write-Ok([string]$Text) { Write-Host "    $Text" -ForegroundColor Green }
function Write-Warn([string]$Text) { Write-Host "    $Text" -ForegroundColor Yellow }
function Write-Fail([string]$Text) { Write-Host "    $Text" -ForegroundColor Red }

# Processes of one app of this checkout, whoever started them.
function Find-StackProcess([string]$Name) {
    $match = $Apps[$Name].Match
    @(Get-CimInstance Win32_Process | Where-Object {
            $_.CommandLine -like "*$Root*" -and $_.CommandLine -like $match
        })
}

# Only the outermost matches: killing their trees takes the children with them.
function Select-TopLevel($Processes) {
    if (-not $Processes) { return }
    $ids = @($Processes | ForEach-Object { $_.ProcessId })
    @($Processes | Where-Object { $ids -notcontains $_.ParentProcessId })
}

function Test-Port([int]$Port) {
    [bool](Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
}

function Get-PortOwner([int]$Port) {
    $conn = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $conn) { return 'unknown' }
    $proc = Get-Process -Id $conn.OwningProcess -ErrorAction SilentlyContinue
    if ($proc) { "$($proc.ProcessName) (pid $($proc.Id))" } else { "pid $($conn.OwningProcess)" }
}

function Test-Docker {
    & docker info 2>&1 | Out-Null
    $LASTEXITCODE -eq 0
}

function Start-DockerEngine {
    Write-Step 'Docker engine'
    if (Test-Docker) { Write-Ok 'running'; return $true }
    $exe = @(
        "$env:LOCALAPPDATA\Programs\DockerDesktop\Docker Desktop.exe",
        "$env:ProgramFiles\Docker\Docker\Docker Desktop.exe"
    ) | Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $exe) { Write-Fail 'not running, and Docker Desktop was not found. Start it, then retry.'; return $false }
    Write-Warn 'not running; starting Docker Desktop (this can take a minute)...'
    Start-Process -FilePath $exe
    $deadline = (Get-Date).AddSeconds(180)
    while ((Get-Date) -lt $deadline) {
        Start-Sleep -Seconds 3
        if (Test-Docker) { Write-Ok 'running'; return $true }
    }
    Write-Fail 'Docker did not become ready within 3 minutes.'
    $false
}

function Start-ComposeServices {
    Write-Step 'Docker services (Postgres, SeaweedFS, pgAdmin, backups)'
    & docker compose -f $ComposeFile up -d --wait --wait-timeout 180 | Out-Host
    if ($LASTEXITCODE -eq 0) { Write-Ok 'healthy'; return $true }
    Write-Fail 'docker compose up failed (see above). "port is already allocated" usually means another'
    Write-Fail 'stack, such as personalexpensesapp, holds 5432/5050/8333/23646: stop it first.'
    $false
}

function Start-App([string]$Name, [string]$File, [string[]]$Arguments, [string]$WorkDir, [int]$TimeoutSec) {
    $app = $Apps[$Name]
    Write-Step "$Name ($($app.Url))"
    $running = @(Find-StackProcess $Name)
    if ($running.Count) {
        Write-Ok "already running (pid $(@(Select-TopLevel $running).ProcessId -join ', '))"
        return $true
    }
    if (Test-Port $app.Port) {
        Write-Fail "port $($app.Port) is used by another program: $(Get-PortOwner $app.Port)"
        return $false
    }
    New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
    $log = Join-Path $LogDir "$Name.log"
    # cmd writes the log. Start-Process -Redirect* would make the app inherit this script's stdout,
    # so whoever reads that output (a pipe, a scheduled task) would wait until the app stops.
    $command = "`"$File`" $($Arguments -join ' ') > `"$log`" 2>&1"
    $proc = Start-Process -FilePath $env:ComSpec -ArgumentList '/d', '/s', '/c', "`"$command`"" `
        -WorkingDirectory $WorkDir -WindowStyle Hidden -PassThru
    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    while ((Get-Date) -lt $deadline -and -not $proc.HasExited) {
        if (Test-Port $app.Port) { Write-Ok "started (pid $($proc.Id)); log: $log"; return $true }
        Start-Sleep -Milliseconds 500
    }
    if ($proc.HasExited) { Write-Fail "exited with code $($proc.ExitCode). Last lines of $log :" }
    else { Write-Fail "did not listen on port $($app.Port) within $TimeoutSec s; it is still starting. Last lines of $log :" }
    Get-Content $log -Tail 20 -ErrorAction SilentlyContinue | ForEach-Object { Write-Host "      $_" }
    $false
}

function Test-McpServer {
    Write-Step 'MCP server (brain-assistant)'
    & node (Join-Path $Root 'scripts\mcp-server.mjs') --check 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) { Write-Fail 'build check failed; run "npm run mcp:build" to see why.'; return $false }
    Write-Ok 'build check passed; Claude Code and Claude Desktop launch it when a session starts.'
    $true
}

function Start-Stack {
    foreach ($required in @(
            @{ Path = $Python; Fix = 'cd backend; python -m venv .venv; uv pip install --python .venv -r requirements.txt (needs uv; see Install in README.md, also for KFrog)' },
            @{ Path = (Join-Path $Root 'node_modules\next\dist\bin\next'); Fix = 'npm install' })) {
        if (-not (Test-Path $required.Path)) {
            Write-Fail "Missing $($required.Path). One-time setup: $($required.Fix)"
            return $false
        }
    }
    if (-not (Start-DockerEngine)) { return $false }
    if (-not (Start-ComposeServices)) { return $false }
    $ok = Start-App 'backend' $Python @('-m', 'uvicorn', 'app.main:app', '--reload') $Backend 120
    $node = (Get-Command node -CommandType Application | Select-Object -First 1).Source
    $ok = (Start-App 'frontend' $node @("`"$Root\node_modules\next\dist\bin\next`"", 'dev') $Root 120) -and $ok
    $ok = (Test-McpServer) -and $ok
    if ($ok) { Start-Process "$UiUrl/dashboard" }
    $ok
}

function Stop-Stack {
    foreach ($name in 'frontend', 'backend', 'mcp') {
        Write-Step $name
        $top = @(Select-TopLevel (Find-StackProcess $name))
        if (-not $top.Count) { Write-Ok 'not running'; continue }
        foreach ($proc in $top) { & taskkill.exe /T /F /PID $proc.ProcessId 2>&1 | Out-Null }
        Write-Ok "stopped (pid $($top.ProcessId -join ', '))"
        if ($name -eq 'mcp') { Write-Warn 'Claude sessions using brain-assistant need /mcp (reconnect) after the next start.' }
    }
    Write-Step 'Docker services'
    if (-not (Test-Docker)) { Write-Ok 'Docker engine not running; nothing to stop'; return $true }
    & docker compose -f $ComposeFile stop | Out-Host
    if ($LASTEXITCODE -ne 0) { Write-Fail 'docker compose stop failed (see above)'; return $false }
    Write-Ok 'stopped (Docker Desktop itself keeps running)'
    $true
}

function Show-Status {
    Write-Step 'Docker services'
    if (Test-Docker) {
        & docker compose -f $ComposeFile ps --all --format 'table {{.Service}}\t{{.State}}\t{{.Status}}' | Out-Host
    }
    else { Write-Warn 'Docker engine not running' }
    foreach ($name in $Apps.Keys) {
        Write-Step $name
        $top = @(Select-TopLevel (Find-StackProcess $name))
        if (-not $top.Count) { Write-Warn 'stopped'; continue }
        if ($name -eq 'mcp') { Write-Ok "$($top.Count) running cop$(if ($top.Count -eq 1) { 'y' } else { 'ies' }), one per Claude session (pid $($top.ProcessId -join ', '))" }
        else { Write-Ok "running at $($Apps[$name].Url) (pid $($top.ProcessId -join ', '))" }
    }
    $true
}

function New-DesktopShortcuts {
    Write-Step 'Desktop shortcuts'
    $shell = New-Object -ComObject WScript.Shell
    $desktop = [Environment]::GetFolderPath('Desktop')
    foreach ($verb in 'Start', 'Stop') {
        $path = Join-Path $desktop "Second Brain - $verb.lnk"
        $link = $shell.CreateShortcut($path)
        $link.TargetPath = Join-Path $PSScriptRoot "$($verb.ToLower())-second-brain.cmd"
        $link.WorkingDirectory = $Root
        $link.Save()
        Write-Ok $path
    }
    $true
}

$ok = switch ($Action) {
    'start' { Start-Stack }
    'stop' { Stop-Stack }
    'status' { Show-Status }
    'shortcuts' { New-DesktopShortcuts }
}
if ($ok) { exit 0 } else { exit 1 }
