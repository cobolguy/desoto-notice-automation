# IT Request — Create a Scheduled Task (Notice Export Automation)

**Requested by:** Kent Hudson
**Server:** *(the internal box where this is installed)*
**What it does:** Runs a nightly Python job that downloads the Paymentus Notice
Export from Tyler Hub, formats it, and drops the CSV on the file share
(`\\forty2\Paymentus\data\output`) for the existing Paymentus SFTP job to pick up.

I don't have rights to create the scheduled task — could you please set it up
with the settings below? Everything is already installed and tested manually.

---

## Task settings

| Field | Value |
|---|---|
| **Name** | `Desoto Notice Export Pipeline` |
| **Trigger** | Daily, **10:00 PM** (server local time) |
| **Action** | Start a program |
| **Program/script** | `C:\automation\desoto-notice-automation\.venv\Scripts\python.exe` |
| **Add arguments** | `code\notice_pipeline.py` |
| **Start in** | `C:\automation\desoto-notice-automation` |

## Required options

- **Run whether the user is logged on or not** (so it fires overnight).
- **Do not** need "Run with highest privileges" (standard/limited is fine).
- Settings tab: **Stop the task if it runs longer than 1 hour**; optionally
  **restart on failure** (e.g., 2 attempts, 5 min apart).

## Run-as account

Please run it under a service account (or an account that will stay valid) that can:
1. **Read** `C:\automation\desoto-notice-automation\code\.env`, and
2. **Write** to the share `\\forty2\Paymentus\data\output`.

*(If you'd prefer a dedicated service account be created for this, that's ideal —
let me know and I'll coordinate.)*

## Timezone note

Please leave the server clock on **Central time** if possible — the 10 PM trigger
uses local time, and Windows handles the daylight-saving shift automatically that way.

---

## Optional: create it via PowerShell instead

The repo includes a script that registers the task with all of the above
(run in an **elevated PowerShell**):

```powershell
cd C:\automation\desoto-notice-automation
.\code\Register-NoticeTask.ps1
```

It will prompt for the run-as account's password.

## How to test after creating it

```powershell
Start-ScheduledTask -TaskName "Desoto Notice Export Pipeline"
```

Then check the log for a `=== Notice pipeline SUCCESS ===` line:
```powershell
Get-Content C:\automation\desoto-notice-automation\paymentus\logs\notice_pipeline_*.log -Tail 20
```
A new `Notice-Export-MMDDYYYY.csv` should also appear in
`\\forty2\Paymentus\data\output`.

Thanks!
— Kent
