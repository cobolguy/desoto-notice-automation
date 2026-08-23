# Watch-NoticeExport.ps1
# Interim nightly runner that needs NO scheduled-task rights and NO admin.
# It loops in your logged-in session and runs the pipeline every day at 10 PM.
#
# HOW TO USE (until IT registers the real Scheduled Task):
#   1. Log in to the server (RDP).
#   2. Launch this (double-click the desktop shortcut, or run it in PowerShell).
#   3. DISCONNECT your RDP session -- click the X / "Disconnect".
#      DO NOT "Sign out" / "Log off" (that kills the session and this loop).
#   4. It now fires nightly on its own. Only log back in + relaunch after a
#      server reboot. (A Startup-folder shortcut can auto-launch it on login --
#      see docs/interim-nightly-runner.md.)
#
# Keep this window open. Closing it stops the loop.

$proj   = $PSScriptRoot
$py     = Join-Path $proj '.venv\Scripts\python.exe'
$script = Join-Path $proj 'code\notice_pipeline.py'
$logdir = Join-Path $proj 'paymentus\logs'
$RUN_HOUR   = 22   # 10 PM, local time
$RUN_MINUTE = 0

function Log($m) {
    $line = "[{0}] {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $m
    Write-Host $line
    if (-not (Test-Path $logdir)) { New-Item -ItemType Directory -Force -Path $logdir | Out-Null }
    Add-Content -Path (Join-Path $logdir 'watch_runner.log') -Value $line
}

if (-not (Test-Path $py)) {
    Log "ERROR: venv Python not found at $py -- create the venv first (see README)."
    Read-Host "Press Enter to close"; exit 1
}

Log "Watcher started. Runs daily at $("{0:00}:{1:00}" -f $RUN_HOUR, $RUN_MINUTE). Keep this window open; DISCONNECT RDP (do not sign out)."

while ($true) {
    $now  = Get-Date
    $next = Get-Date -Hour $RUN_HOUR -Minute $RUN_MINUTE -Second 0
    if ($next -le $now) { $next = $next.AddDays(1) }
    $wait = $next - $now
    Log ("Next run at {0:yyyy-MM-dd HH:mm} (in {1:hh\:mm\:ss})." -f $next, $wait)

    Start-Sleep -Seconds ([int]$wait.TotalSeconds)

    Log "Starting pipeline..."
    try {
        & $py $script
        Log ("Pipeline finished, exit code {0}." -f $LASTEXITCODE)
    } catch {
        Log ("ERROR running pipeline: {0}" -f $_.Exception.Message)
    }

    # Nudge past 10:00 so the next loop schedules tomorrow, not today again.
    Start-Sleep -Seconds 90
}
