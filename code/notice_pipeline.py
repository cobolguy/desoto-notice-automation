#!/usr/bin/env python3
"""Nightly end-to-end pipeline for the Paymentus Notice Export.

Runs on the Desoto internal Windows box via Task Scheduler (daily ~10pm CST):

    1. Download  notice-export.xlsx  from Tyler Hub   (notice_download.py)
    2. Format    → Paymentus-ready .csv               (paymentus_bill_notice_format.py)
    3. Deliver   copy the .csv onto the internal file share
                 (where Paymentus's own job SFTPs it out)

Any failure logs the error, sends an alert (if SMTP is configured), and exits
non-zero — a silent miss must never leave Paymentus with no file or a stale one.

Config (environment — see code/.env.example; all NOTICE_* from notice_download
plus these):
    NOTICE_SHARE_DIR       destination folder / UNC path for the final .csv
                           (e.g. \\\\desoto-fs\\paymentus\\in). REQUIRED to deliver.
    NOTICE_DELIVER_AS      filename to write on the share (default: same as the
                           generated .csv, e.g. Notice-Export.csv)
    NOTICE_LOG_DIR         where run logs go (default: ./paymentus/logs)

    # Optional failure alerts (stdlib smtplib — no extra deps):
    ALERT_SMTP_HOST, ALERT_SMTP_PORT (default 587), ALERT_SMTP_USER,
    ALERT_SMTP_PASSWORD, ALERT_FROM, ALERT_TO (comma-separated)
"""
from __future__ import annotations

import os
import shutil
import smtplib
import sys
import traceback
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path

# Reuse the two building blocks we already have.
import notice_download as dl
from paymentus_bill_notice_format import process

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = PROJECT_ROOT / "paymentus" / "output"
LOG_DIR = Path(os.environ.get("NOTICE_LOG_DIR", str(PROJECT_ROOT / "paymentus" / "logs")))

SHARE_DIR = os.environ.get("NOTICE_SHARE_DIR", "")
DELIVER_AS = os.environ.get("NOTICE_DELIVER_AS", "")

MIN_CSV_BYTES = 1_000_000  # a real export is ~10 MB; anything tiny is suspect


def log(msg: str) -> None:
    line = f"[{datetime.now().isoformat(timespec='seconds')}] {msg}"
    print(line, flush=True)
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        # One rolling log file per day.
        stamp = datetime.now().strftime("%Y%m%d")
        with open(LOG_DIR / f"notice_pipeline_{stamp}.log", "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass  # logging must never break the run


def send_alert(subject: str, body: str) -> None:
    host = os.environ.get("ALERT_SMTP_HOST")
    to = os.environ.get("ALERT_TO")
    if not host or not to:
        log("No SMTP/ALERT_TO configured — skipping email alert.")
        return
    try:
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = os.environ.get("ALERT_FROM", os.environ.get("ALERT_SMTP_USER", ""))
        msg["To"] = to
        msg.set_content(body)
        port = int(os.environ.get("ALERT_SMTP_PORT", "587"))
        with smtplib.SMTP(host, port, timeout=30) as s:
            s.starttls()
            user = os.environ.get("ALERT_SMTP_USER")
            pw = os.environ.get("ALERT_SMTP_PASSWORD")
            if user and pw:
                s.login(user, pw)
            s.send_message(msg)
        log(f"Alert email sent to {to}")
    except Exception as e:
        log(f"WARNING: failed to send alert email: {e}")


def deliver(csv_path: Path) -> Path:
    """Copy the finished CSV onto the internal file share, then verify it landed."""
    if not SHARE_DIR:
        sys.exit("ERROR: NOTICE_SHARE_DIR is not set — cannot deliver the file.")

    size = csv_path.stat().st_size
    if size < MIN_CSV_BYTES:
        sys.exit(
            f"ERROR: generated CSV is only {size} bytes (< {MIN_CSV_BYTES}); "
            "refusing to deliver a suspect/empty file."
        )

    share = Path(SHARE_DIR)
    dest = share / (DELIVER_AS or csv_path.name)

    # Write to a temp name on the share, then atomically rename, so the
    # Paymentus job never grabs a half-copied file.
    tmp = dest.with_suffix(dest.suffix + ".part")
    shutil.copyfile(csv_path, tmp)
    os.replace(tmp, dest)

    landed = dest.stat().st_size
    if landed != size:
        sys.exit(f"ERROR: delivered size {landed} != source {size}; delivery incomplete.")
    log(f"Delivered {dest} ({landed:,} bytes)")
    return dest


def run() -> None:
    log("=== Notice pipeline start ===")

    # One timestamp for the whole run so the .xlsx and .csv names match, even
    # if the run straddles midnight.
    when = datetime.now()

    # 1. Download → Notice-Export-MMDDYYYY.xlsx
    xlsx_path = dl.download_notice_export(when=when)
    log(f"Downloaded: {xlsx_path}")

    # 2. Format → Notice-Export-MMDDYYYY.csv (cp1252, 0.00 amounts, MM/DD/YYYY)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    csv_path = OUTPUT_DIR / f"Notice-Export-{when.strftime('%m%d%Y')}.csv"
    process(xlsx_path, OUTPUT_DIR, out_path=csv_path)
    log(f"Formatted:  {csv_path}")

    # 3. Deliver to the share (skip cleanly if not configured yet).
    if SHARE_DIR:
        deliver(csv_path)
    else:
        log(
            "NOTICE_SHARE_DIR not set — skipping delivery. "
            f"CSV ready for manual upload: {csv_path}"
        )

    log("=== Notice pipeline SUCCESS ===")


def main() -> None:
    try:
        run()
    except SystemExit as e:
        # sys.exit("ERROR: ...") from any step lands here with a string code.
        msg = str(e.code) if e.code not in (None, 0) else ""
        if msg:
            log(msg)
            send_alert("[Desoto] Notice pipeline FAILED", msg)
            raise
    except Exception:
        tb = traceback.format_exc()
        log("UNHANDLED ERROR:\n" + tb)
        send_alert("[Desoto] Notice pipeline FAILED", tb)
        sys.exit(1)


if __name__ == "__main__":
    main()
