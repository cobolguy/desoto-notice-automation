<#
    Register-NoticeTask.ps1
    Registers the nightly Paymentus Notice Export pipeline as a Windows
    Scheduled Task on the Desoto internal box.

    Run in an ELEVATED PowerShell (Run as Administrator) from anywhere:
        .\code\Register-NoticeTask.ps1

    The task:
      - fires daily at 10:00 PM LOCAL time (set the box to Central so DST is
        handled automatically),
      - runs whether the user is logged on or not,
      - runs run_notice_pipeline.bat (which calls the venv Python), and
      - retries a couple of times on failure, capped at a 1-hour run limit.

    You'll be prompted for the run-as account's password. That account must be
    able to (a) read code\.env and (b) write to the destination file share.
    Prefer a dedicated service account over a personal login.
#>
param(
    [string]$TaskName  = "Desoto Notice Export Pipeline",
    [string]$At        = "10:00PM",
    [string]$RunAsUser = "$env:USERDOMAIN\$env:USERNAME"
)

$ErrorActionPreference = "Stop"

# Project root = parent of this script's folder (code\).
$proj = Split-Path -Parent $PSScriptRoot
$bat  = Join-Path $PSScriptRoot "run_notice_pipeline.bat"

if (-not (Test-Path $bat)) { throw "Cannot find $bat" }

Write-Host "Project root : $proj"
Write-Host "Task action  : $bat"
Write-Host "Schedule     : daily at $At (local time)"
Write-Host "Run-as user  : $RunAsUser"
Write-Host ""

$action = New-ScheduledTaskAction -Execute $bat -WorkingDirectory $proj

$trigger = New-ScheduledTaskTrigger -Daily -At $At

$settings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -RestartCount 2 `
    -RestartInterval (New-TimeSpan -Minutes 5) `
    -ExecutionTimeLimit (New-TimeSpan -Hours 1) `
    -MultipleInstances IgnoreNew

# Prompt for the run-as password; -User + -Password => "run whether logged on
# or not" (password logon), which is what lets it run unattended at night.
$cred = Get-Credential -UserName $RunAsUser `
    -Message "Password for the account that runs the task (needs share write + read of code\.env)"

try {
    Register-ScheduledTask `
        -TaskName $TaskName `
        -Action $action `
        -Trigger $trigger `
        -Settings $settings `
        -User $cred.UserName `
        -Password $cred.GetNetworkCredential().Password `
        -RunLevel Limited `
        -Description "Downloads Notice-Export.xlsx from Tyler Hub, formats it for Paymentus, and delivers the CSV to the file share. See docs/notice-automation-deployment.md." `
        -Force `
        -ErrorAction Stop
}
catch {
    Write-Host ""
    Write-Host "FAILED to register the task: $($_.Exception.Message)" -ForegroundColor Red
    if ("$($_.Exception.Message)" -match "0x80070005|Access is denied") {
        Write-Host "Access denied even when elevated usually means a GPO/right on this" -ForegroundColor Yellow
        Write-Host "server blocks task registration. This needs IT (Matthew). The run-as" -ForegroundColor Yellow
        Write-Host "account ($($cred.UserName)) also needs the 'Log on as a batch job' right." -ForegroundColor Yellow
    }
    exit 1
}

Write-Host ""
Write-Host "Registered scheduled task '$TaskName'." -ForegroundColor Green
Write-Host "Test it now with:  Start-ScheduledTask -TaskName '$TaskName'"
Write-Host "Watch the log:     Get-Content .\paymentus\logs\task_run.log -Wait"
