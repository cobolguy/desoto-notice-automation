# Desoto Notice Export Automation

Automates the nightly Paymentus **Notice Export** for the City of Desoto (part of
the STW → Tyler/Munis utility-billing conversion). Three steps, run as one job:

1. **Download** `Notice-Export.xlsx` from **Tyler Hub** (Okta login → File Transfer).
2. **Format** it into a Paymentus-ready CSV (cp1252, `0.00` amounts, `MM/DD/YYYY` dates).
3. **Deliver** the CSV to the internal file share `\\forty2\Paymentus\data\output`,
   where Desoto's own Paymentus job SFTPs it out.

Output files are date-stamped `Notice-Export-MMDDYYYY.{xlsx,csv}`.

> This repo is the **canonical home** for the Notice Export automation *and* the
> Paymentus bill-notice formatter (`code/paymentus_bill_notice_format.py`). The
> broader validation work lives in a sibling repo `desoto-validation`; a copy of
> the formatter used to live there but was removed to avoid drift — **make
> formatter changes here.**

## How it runs in production

Deployed on a Desoto internal Windows server as a **Windows service via NSSM**
(`DesotoNoticeExport`), running `code/notice_service.py` — a long-lived loop that
fires the pipeline daily at **10 PM local**. Live since 2026-08-23.

Why a service and not Task Scheduler: on that box `Register-ScheduledTask` returns
`Access is denied` (`0x80070005`) even elevated (a Task-Scheduler-specific GPO),
**and the server reboots every morning** (which kills any logged-in-session
approach). A service starts at boot with no login, so it survives the reboot.
Service *creation* is permitted there; task creation is not. See
`docs/service-with-nssm.md`.

## Files

| Path | Role |
|---|---|
| `code/notice_download.py` | Browser step (Playwright): Okta login → File Transfer → download the .xlsx |
| `code/paymentus_bill_notice_format.py` | Formats the .xlsx → Paymentus CSV |
| `code/notice_pipeline.py` | Orchestrator: download → format → deliver → alert (run-once) |
| `code/notice_service.py` | **Service payload**: long-lived loop that runs the pipeline at 10 PM daily |
| `code/run_notice_pipeline.bat` | Task Scheduler wrapper (if IT ever registers a task instead) |
| `code/Register-NoticeTask.ps1` | Registers a scheduled task (blocked on the current box) |
| `Run-NoticeExport.ps1` | Manual click-to-run launcher (desktop shortcut) |
| `Watch-NoticeExport.ps1` | Interim session-loop runner (unused; dies on reboot) |
| `code/.env.example` | Config template — copy to `code/.env` (gitignored) |
| `docs/service-with-nssm.md` | **Production deploy** — the service route |
| `docs/notice-automation-deployment.md` | General Windows-box setup |
| `docs/interim-nightly-runner.md` | Session-loop fallback (superseded by the service) |
| `docs/it-request-scheduled-task.md` | Handoff to IT if the scheduled-task route is ever used |

Working files (downloads, CSVs, logs, error screenshots) land under `paymentus/`
(gitignored). Logs: `paymentus/logs/notice_service.log`, `notice_pipeline_*.log`.

## Environment

- **Python 3.14.x** (pinned deps `greenlet`/`playwright` are built per-minor
  `cp314`; any 3.14.x is fine, 3.13 will fail). Own `.venv` per machine.
- Deps: `pip install -r requirements.txt` then **`python -m playwright install
  chromium`** (the browser is required and not a pip dep).
- Config from `code/.env` (see `.env.example`). Real env vars take precedence over
  `.env` (`setdefault`).

## Non-obvious gotchas (hard-won — don't re-learn these)

- **Full Chromium required.** Launch with `channel="chromium"`, NOT the default
  headless-shell — the Tyler SPA renders blank ("Loading…") in the shell. This is
  why `playwright install chromium` matters and why headless works only this way.
- **Service must run as `ISNTDOMAIN\ERPRemote`, not LocalSystem.** SYSTEM hits the
  network as the computer account and can't write `\\forty2` — delivery would fail
  silently. Set the account on the service's Log On tab (`services.msc`); that
  grants "Log on as a service" locally.
- **`.env` is read in Python, not shell-sourced.** Passwords contain `$`/`%`;
  shell `source` mangles them. The loader also tolerates ANSI/cp1252/BOM because
  Notepad saves `.env` that way (a strict UTF-8 read crashed on `0x97` em dash).
- **`networkidle` never fires** — the Tyler SPA polls continuously. Wait for the
  post-login URL redirect and concrete elements instead.
- **Deep-link to File Transfer** (`NOTICE_FT_URL`) after login, skipping the whole
  menu. The file grid is **virtual-scrolled (~68 rows)**, so the target row isn't
  in the DOM until surfaced — use the grid's built-in find (`brow_find` / Ctrl+F),
  type the filename, then **double-click** the row (double-click = select + Accept).
- **Point the service at `notice_service.py`, not `notice_pipeline.py`.** The
  pipeline exits after one run; a service would restart it in a tight loop and
  download all day.
- **Paymentus CSV format was reverse-engineered** from a manually-uploaded file
  Paymentus *accepted*: cp1252 encoding, `MM/DD/YYYY` dates, fixed `0.00` amounts,
  zip trimmed to 5 digits, and no "bill" in the output filename. The written spec
  (UTF-8, MMDDYYYY, integer amounts) was *rejected*. Don't "fix" it back to spec.

## Working on this

- Test locally on a Mac (headed): set `HEADLESS=0` in `code/.env`, then
  `python code/notice_pipeline.py`. With `NOTICE_SHARE_DIR` unset it skips delivery
  and leaves the CSV in `paymentus/output/` (the share isn't reachable off the
  Desoto network anyway).
- After changing code and `git pull` on the box: **`Restart-Service DesotoNoticeExport`**.
- Deploy target box is slated for retirement; keep the bundle self-contained so
  re-homing is `git clone` + venv + deps + `.env` + reinstall the service.

## Open / nice-to-have

- Swap the personal Okta login (`NOTICE_USERNAME`) for a **dedicated service
  account** (survives password changes; decouples from a person).
