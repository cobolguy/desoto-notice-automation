# Notice Export Automation — Deployment

Automates the nightly Paymentus Notice Export: downloads `Notice-Export.xlsx`
from Tyler Hub, formats it into a Paymentus-ready CSV, and delivers the CSV to
the internal file share (where Paymentus's own job SFTPs it out).

Runs as a Windows Scheduled Task on the Desoto internal box, daily at 10 PM CST.

## Pieces

| File | Role |
|---|---|
| `code/notice_download.py` | Browser step: Okta login → File Transfer → download the .xlsx |
| `code/paymentus_bill_notice_format.py` | Formats the .xlsx → Paymentus CSV (cp1252, `0.00`, `MM/DD/YYYY`) |
| `code/notice_pipeline.py` | Orchestrator: download → format → deliver → alert-on-failure |
| `code/run_notice_pipeline.bat` | Task Scheduler wrapper (calls the venv Python, logs output) |
| `code/Register-NoticeTask.ps1` | Registers the scheduled task |
| `code/.env.example` | Config template — copy to `code/.env` (gitignored) and fill in |

## How the browser step works (notes for future maintenance)

- Starts at `https://cityofdesototx.tylerhub.com/`, which redirects to Okta
  (`tyler-cityofdesototx.okta.com`). Login is username → **Next** → password →
  **Sign In**. No MFA currently.
- After login it **deep-links straight to File Transfer**
  (`NOTICE_FT_URL`), skipping the whole Tyler menu.
- The export directory grid is **virtual-scrolled (~68 rows)**, so the target
  row isn't in the DOM until surfaced. The script uses the grid's built-in find
  (`brow_find` / Ctrl+F), types the filename, then **double-clicks** the row to
  download (double-click = select + Accept).
- Before clicking find, the script waits for the **`brow_find` button to be
  visible** — *not* the page title "Choose the Exported File". That title text
  renders as 3 DOM nodes and the first is a hidden template span, so waiting on
  the text selector times out even though the page loaded fine (see Gotchas).
- Must run with the **full Chromium** (`channel="chromium"`), not the headless
  shell — the Tyler SPA renders blank in the shell. Works headless this way.
- Credentials are read from `code/.env` **in Python** (not shell-sourced), so
  passwords containing `$` / `%` survive intact.

## One-time setup on the Windows box

1. **Install Python 3.14** (add to PATH).
2. **Get the code** onto the box (git clone or copy the project folder).
3. **Create the venv and install deps** (from the project root):
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   .\.venv\Scripts\python.exe -m playwright install chromium
   ```
4. **Configure** — copy and edit the env file:
   ```powershell
   Copy-Item code\.env.example code\.env
   notepad code\.env
   ```
   Set at minimum:
   - `NOTICE_USERNAME` / `NOTICE_PASSWORD` — **use a dedicated service account**, not a personal login
   - `HEADLESS=1`
   - `NOTICE_SHARE_DIR` — UNC path of the destination share: `\\forty2\Paymentus\data\output`
   - `NOTICE_DELIVER_AS` — leave blank to keep the date-stamped name (`Notice-Export-MMDDYYYY.csv`); set only if the Paymentus job expects a fixed name
   - Optional `ALERT_SMTP_*` / `ALERT_TO` for failure emails
5. **Test manually** before scheduling:
   ```powershell
   .\.venv\Scripts\python.exe code\notice_pipeline.py
   ```
   Confirm the CSV lands on the share and looks right.
6. **Register the scheduled task** (elevated PowerShell):
   ```powershell
   .\code\Register-NoticeTask.ps1
   ```
   You'll be prompted for the run-as account's password. That account needs to
   read `code\.env` and write to the share.

## Operate

- **Run on demand:** `Start-ScheduledTask -TaskName "Desoto Notice Export Pipeline"`
- **Logs:** `paymentus\logs\task_run.log` (task-level) and
  `paymentus\logs\notice_pipeline_YYYYMMDD.log` (per-run detail)
- **On failure:** the pipeline exits non-zero and emails the alert list (if SMTP
  is configured). A download under 100 KB or a CSV under 1 MB is rejected rather
  than delivered.

## Gotchas / maintenance

- **Timezone:** the trigger fires at 10 PM *local* time. Keep the box set to
  **Central** so 10 PM stays 10 PM through DST (Task Scheduler handles DST).
- **Password rotation:** if the Okta account password changes, update `code\.env`.
  A service account avoids breakage from personal password changes.
- **Selectors:** if Tyler changes the app, the likely break points are the login
  fields, `NOTICE_FT_URL`, "Download from export directory", or `brow_find`. Re-capture
  with `python -m playwright codegen <url>` and update `notice_download.py`.
- **60s timeout on "Choose the Exported File" (fixed 2026-09-01):** the download
  step used to time out on `wait_for_selector("text=Choose the Exported File")`
  even though the File Transfer page had rendered. That title text resolves to 3
  DOM nodes and Playwright waits for the *first* — a hidden template span — to
  become visible, which never happens. Fix: wait for the visible `brow_find`
  button (the element clicked next) instead of the ambiguous title text. If a
  similar hang reappears on another step, prefer waiting on the specific element
  you act on, and add `>> visible=true` (or `.filter(visible=True)`) when a text
  match could resolve to multiple nodes.
- **Server deprecation:** this box is slated for retirement. To move: copy the
  project folder to the new box and redo steps 1–6. Keep the bundle self-contained
  so it's lift-and-shift.
