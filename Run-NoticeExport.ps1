# Run-NoticeExport.ps1
# Manual run of the nightly Notice Export pipeline (download -> format -> deliver).
# Meant to be launched from a desktop shortcut until the Scheduled Task is set up.
#
# Desktop shortcut target:
#   powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\automation\desoto-notice-automation\Run-NoticeExport.ps1"
#
# Keep this file in the repo root; it locates the venv + script relative to itself.

$proj   = $PSScriptRoot
$py     = Join-Path $proj '.venv\Scripts\python.exe'
$script = Join-Path $proj 'code\notice_pipeline.py'

Write-Host "Notice Export - manual run" -ForegroundColor Cyan
Write-Host "Project: $proj`n"

if (-not (Test-Path $py)) {
    Write-Host "ERROR: venv Python not found at $py" -ForegroundColor Red
    Write-Host "Create the venv first (see README): python -m venv .venv" -ForegroundColor Yellow
    Read-Host "`nPress Enter to close"
    exit 1
}

$code = 0
try {
    & $py $script
    $code = $LASTEXITCODE
} catch {
    Write-Host "ERROR: $_" -ForegroundColor Red
    $code = 1
}

Write-Host ""
if ($code -eq 0) {
    Write-Host "SUCCESS - CSV is in paymentus\output (and delivered to the share if configured)." -ForegroundColor Green
} else {
    Write-Host "FAILED (exit $code) - check paymentus\logs\notice_pipeline_*.log" -ForegroundColor Red
}
Read-Host "`nPress Enter to close"
