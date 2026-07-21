# Desoto Notice Export Automation

Automates the nightly Paymentus Notice Export for the City of Desoto:

1. **Download** `Notice-Export.xlsx` from Tyler Hub (Okta login → File Transfer)
2. **Format** it into a Paymentus-ready CSV (cp1252, `0.00` amounts, `MM/DD/YYYY` dates)
3. **Deliver** the CSV to the internal file share, where Paymentus's own job SFTPs it out

Runs as a Windows Scheduled Task on the Desoto internal box, daily at 10 PM CST.
Output files are date-stamped `Notice-Export-MMDDYYYY.{xlsx,csv}`.

> This repo is the **canonical home** for the Notice Export automation and the
> Paymentus bill-notice formatter. It is deployed to the Desoto server via
> `git pull`. Client data and generated files are never committed.

## Layout

| Path | Role |
|---|---|
| `code/notice_download.py` | Browser step (Playwright): login → File Transfer → download |
| `code/paymentus_bill_notice_format.py` | Formats the .xlsx → Paymentus CSV |
| `code/notice_pipeline.py` | Orchestrator: download → format → deliver → alert |
| `code/run_notice_pipeline.bat` | Task Scheduler wrapper (venv Python + logging) |
| `code/Register-NoticeTask.ps1` | Registers the scheduled task |
| `code/.env.example` | Config template — copy to `code/.env` (gitignored) |
| `docs/notice-automation-deployment.md` | Full Windows-box deployment guide |

Working files (downloads, CSVs, logs, error screenshots) land under `paymentus/`
(gitignored).

## Quick start (local / Mac, for testing)

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m playwright install chromium

cp code/.env.example code/.env    # then edit: credentials, HEADLESS, share path
python code/notice_pipeline.py
```

With `NOTICE_SHARE_DIR` unset the pipeline skips delivery and leaves the CSV in
`paymentus/output/` for manual upload — handy when testing off-network.

## Deploy to the Desoto server

See **[docs/notice-automation-deployment.md](docs/notice-automation-deployment.md)**.
Short version: `git clone`, create the venv, `pip install -r requirements.txt`,
`python -m playwright install chromium`, fill `code/.env` (`HEADLESS=1` + share
path + credentials), then run `code/Register-NoticeTask.ps1` (elevated). To
update later: `git pull` and, if deps changed, re-run `pip install`.

## Notes

- Requires the **full Chromium** (`python -m playwright install chromium`), not
  the headless shell — the Tyler SPA renders blank in the shell.
- Credentials live in `code/.env` (read directly by Python, never shell-sourced)
  or the box's environment — never in git. Use a dedicated **service account**.
- Keep the box on **Central time** so the 10 PM trigger tracks DST automatically.
