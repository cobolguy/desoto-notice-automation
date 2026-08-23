# Interim Nightly Runner (no Scheduled Task / no admin needed)

Use this until IT registers the real Windows Scheduled Task (blocked by a
group-policy / user-right on this server: `Register-ScheduledTask` returns
`Access is denied` / `0x80070005` even when elevated).

`Watch-NoticeExport.ps1` runs a loop **in your logged-in session** that fires the
pipeline every day at 10 PM. Because a **disconnected** RDP session keeps
running, you log in once, start it, then disconnect — and it runs nightly on its
own.

## Nightly / one-time setup

1. Log in to the server via RDP.
2. Start the watcher — double-click the desktop shortcut (below), or in PowerShell:
   ```powershell
   cd C:\automation\desoto-notice-automation
   powershell -NoProfile -ExecutionPolicy Bypass -File .\Watch-NoticeExport.ps1
   ```
   Leave the window open.
3. **Disconnect** the RDP session — click the **X** or **Disconnect**.
   **Do NOT choose "Sign out" / "Log off"** — that ends the session and stops the loop.

That's it. It fires at 10 PM each night. You only need to log back in and restart
it after a **server reboot**.

## Make it auto-start after a reboot (optional, still no admin)

Put a shortcut in your Startup folder so the watcher launches automatically when
you log in (so after a reboot you just log in and disconnect — no manual start):

1. Press `Win+R`, type `shell:startup`, Enter. (Opens your Startup folder.)
2. Create a shortcut in there with this target:
   ```
   powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\automation\desoto-notice-automation\Watch-NoticeExport.ps1"
   ```
3. Name it **Notice Export Watcher**.

## Desktop shortcut (to start it manually)

Same target as above — right-click Desktop → New → Shortcut, paste:
```
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\automation\desoto-notice-automation\Watch-NoticeExport.ps1"
```

## Verify it's working

- The window shows a `Next run at ...` line, and each night a
  `Starting pipeline...` / `Pipeline finished, exit code 0.` pair.
- Log: `paymentus\logs\watch_runner.log` (watcher) and
  `paymentus\logs\notice_pipeline_*.log` (each run's detail).
- A new `Notice-Export-MMDDYYYY.csv` lands in `\\forty2\Paymentus\data\output`.

## The one thing that can defeat this

If IT enforces a **"disconnected session time limit"** GPO, Windows will log off
your disconnected session after that timeout and the loop stops. To check: start
it, disconnect, and confirm the next morning that it ran (log + file on share).
If it didn't, that policy is the cause and the real Scheduled Task (IT) is the
only fix.

> This is a stopgap. The durable solution is the Scheduled Task in
> `docs/it-request-scheduled-task.md` — keep chasing IT for that.
