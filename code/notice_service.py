#!/usr/bin/env python3
"""Long-running service payload: fire the Notice Export pipeline daily at 10 PM.

This is the process a Windows service (e.g. via NSSM) should run. Unlike
notice_pipeline.py (which runs once and exits), this loops forever and sleeps
until the next scheduled time, so a service manager keeps ONE stable process
alive instead of thrashing/restarting a short-lived script.

Install (elevated), running as the account that can write the share:
    nssm install DesotoNoticeExport "<proj>\\.venv\\Scripts\\python.exe" "<proj>\\code\\notice_service.py"
    nssm set DesotoNoticeExport AppDirectory "<proj>"
    nssm set DesotoNoticeExport Start SERVICE_AUTO_START
    # then set the Log On account to ISNTDOMAIN\\ERPRemote via services.msc
See docs/service-with-nssm.md.
"""
from __future__ import annotations

import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
VENV_PY = PROJECT_ROOT / ".venv" / "Scripts" / "python.exe"
PIPELINE = PROJECT_ROOT / "code" / "notice_pipeline.py"
LOG_DIR = PROJECT_ROOT / "paymentus" / "logs"

RUN_HOUR = 14    # TEMP TEST 2:30 PM — REVERT TO 22 (10 PM) AFTER TEST
RUN_MINUTE = 30


def log(msg: str) -> None:
    line = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"
    print(line, flush=True)
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        with open(LOG_DIR / "notice_service.log", "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass  # logging must never crash the service


def seconds_until_next_run() -> tuple[float, datetime]:
    now = datetime.now()
    nxt = now.replace(hour=RUN_HOUR, minute=RUN_MINUTE, second=0, microsecond=0)
    if nxt <= now:
        nxt += timedelta(days=1)
    return (nxt - now).total_seconds(), nxt


def sleep_responsively(seconds: float) -> None:
    """Sleep in short chunks so a service Stop is acted on promptly."""
    end = time.monotonic() + seconds
    while True:
        remaining = end - time.monotonic()
        if remaining <= 0:
            return
        time.sleep(min(remaining, 60))


def run_pipeline() -> None:
    # Prefer the venv python; fall back to the current interpreter.
    py = str(VENV_PY) if VENV_PY.exists() else sys.executable
    log("Starting pipeline...")
    try:
        rc = subprocess.call([py, str(PIPELINE)])
        log(f"Pipeline finished, exit code {rc}.")
    except Exception as e:
        log(f"ERROR running pipeline: {e}")


def main() -> None:
    log(f"Service loop started; daily run at {RUN_HOUR:02d}:{RUN_MINUTE:02d} local.")
    while True:
        secs, nxt = seconds_until_next_run()
        log(f"Next run at {nxt:%Y-%m-%d %H:%M} (in {secs / 3600:.2f} h).")
        sleep_responsively(secs)
        run_pipeline()
        # Nudge past the scheduled minute so the next loop targets tomorrow.
        time.sleep(90)


if __name__ == "__main__":
    main()
