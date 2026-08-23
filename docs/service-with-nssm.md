# Run as a Windows Service via NSSM (survives the daily reboot)

A Windows **service** starts at boot with no login, so it survives the server's
daily morning reboot — unlike a logged-in session loop. This is the best
self-service option **if service creation is permitted** on this box.

The service runs `code/notice_service.py`, a long-lived loop that sleeps until
10 PM and fires the pipeline (do **not** point the service at
`notice_pipeline.py` — that exits immediately and the service would restart it
in a tight loop, downloading all day).

## Step 0 — Probe whether you can create a service at all

The Scheduled Task denial (`0x80070005`) may be Task-Scheduler-specific (services
still work) or a broader restriction (services blocked too). Find out first, in
an **elevated PowerShell**:

```powershell
sc.exe create DesotoSvcTest binPath= "C:\Windows\System32\cmd.exe"
```

- `[SC] CreateService SUCCESS` → allowed. Remove the probe: `sc.exe delete DesotoSvcTest`, then continue.
- `Access is denied` → services are blocked too. Stop — this needs IT (the
  Scheduled Task in `docs/it-request-scheduled-task.md`).

## Step 1 — Get NSSM

Download NSSM (nssm.exe, the `win64` build) from https://nssm.cc/download and put
`nssm.exe` somewhere handy, e.g. `C:\automation\nssm.exe`.

## Step 2 — Install the service (elevated PowerShell)

```powershell
$proj = "C:\automation\desoto-notice-automation"
$py   = "$proj\.venv\Scripts\python.exe"

C:\automation\nssm.exe install DesotoNoticeExport "$py" "$proj\code\notice_service.py"
C:\automation\nssm.exe set DesotoNoticeExport AppDirectory "$proj"
C:\automation\nssm.exe set DesotoNoticeExport Start SERVICE_AUTO_START
C:\automation\nssm.exe set DesotoNoticeExport AppStdout "$proj\paymentus\logs\service_stdout.log"
C:\automation\nssm.exe set DesotoNoticeExport AppStderr "$proj\paymentus\logs\service_stderr.log"
C:\automation\nssm.exe set DesotoNoticeExport DisplayName "Desoto Notice Export"
C:\automation\nssm.exe set DesotoNoticeExport Description "Downloads the Paymentus Notice Export nightly at 10 PM, formats it, and delivers the CSV to the file share."
```

## Step 3 — Run it as ERPRemote (REQUIRED for the share write)

By default a service runs as **LocalSystem**, which reaches `\\forty2` as the
*computer* account and almost certainly can't write there — delivery would fail
silently. Run it as the account that already writes the share:

1. `services.msc` → **Desoto Notice Export** → Properties → **Log On** tab.
2. Select **This account**, enter `ISNTDOMAIN\ERPRemote` and its password.
3. OK. Windows grants that account **"Log on as a service"** automatically on
   this machine (unless a domain GPO overrides it — if the service won't start
   with a logon error, that right is the thing to check).

## Step 4 — Start and verify

```powershell
Start-Service DesotoNoticeExport
Get-Content C:\automation\desoto-notice-automation\paymentus\logs\notice_service.log -Tail 20
```

Expect a `Service loop started...` line and a `Next run at ...` line. To confirm
end-to-end without waiting for 10 PM, temporarily set `RUN_HOUR`/`RUN_MINUTE` in
`code\notice_service.py` to a minute from now, restart the service
(`Restart-Service DesotoNoticeExport`), watch the log + the share, then set it
back to 22:00 and restart again.

After the next morning reboot, confirm the service came back on its own:
```powershell
Get-Service DesotoNoticeExport      # Status should be Running
```

## Managing it

```powershell
Restart-Service DesotoNoticeExport            # after a code change / git pull
Stop-Service DesotoNoticeExport
C:\automation\nssm.exe remove DesotoNoticeExport confirm   # uninstall
```

## Gotchas

- **LocalSystem can't write the share** — must run as ERPRemote (Step 3).
- **Point it at `notice_service.py`, not `notice_pipeline.py`** (loop vs. run-once).
- **After `git pull`** with code changes, `Restart-Service DesotoNoticeExport`.
- If IT later creates the real Scheduled Task, **remove this service** so the job
  doesn't run twice: `nssm remove DesotoNoticeExport confirm`.
