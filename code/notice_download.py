#!/usr/bin/env python3
"""Automated download of the Notice Export from the web app (Okta-protected).

Full nightly pipeline lives in `notice_pipeline.py`; this module owns ONLY the
browser step: log in through Okta, navigate the menu, trigger the export, and
save the downloaded .xlsx to a known location.

The menu-navigation selectors marked `# TODO(codegen)` are placeholders — we
capture the real ones by recording the manual click-through with:

    source .venv/bin/activate
    python -m playwright codegen <APP_URL>

then paste the generated locator calls into `navigate_and_download()` and harden
them (explicit waits / roles instead of brittle CSS).

Prototype on the Mac (headed, HEADLESS=0) to get the flow right, then run
headless on the Windows box via Task Scheduler.

Config (environment variables — never hardcode secrets):
    NOTICE_APP_URL     entry URL (the Okta-protected app landing page)
    NOTICE_USERNAME    Okta username (dedicated service account)
    NOTICE_PASSWORD    Okta password
    NOTICE_DOWNLOAD_DIR where to save the .xlsx (default: ./paymentus)
    NOTICE_FILENAME    exact filename to select in the export dir (fixed name)
    HEADLESS           "0" to watch the browser (prototype), "1" headless (prod)
    NOTICE_TIMEOUT_MS  per-step timeout in ms (default 60000)
    NOTICE_DL_TIMEOUT_MS download wait in ms — the export is slow (default 300000)
"""
from __future__ import annotations

import os
import sys
from datetime import datetime
from pathlib import Path

from playwright.sync_api import (
    Download,
    Page,
    TimeoutError as PWTimeout,
    sync_playwright,
)

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    """Read KEY=VALUE lines from `path` into os.environ (without overriding
    already-set vars). Values are taken LITERALLY — no shell expansion — so
    passwords containing $ , % , etc. survive intact. Optional surrounding
    single/double quotes are stripped.
    """
    if not path.exists():
        return
    # .env is often saved by Notepad as ANSI/cp1252 (or UTF-8 with a BOM), so a
    # strict UTF-8 read can choke on bytes like 0x97 (em dash). Decode
    # tolerantly: UTF-8 (with BOM), then Windows-1252, then latin-1 (never fails).
    data = path.read_bytes()
    text = None
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key, val = key.strip(), val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
            val = val[1:-1]
        os.environ.setdefault(key, val)


# Load code/.env (next to this file) before reading config. Real env vars set
# by Task Scheduler on the Windows box take precedence (setdefault).
_load_dotenv(Path(__file__).resolve().parent / ".env")


def _env(name: str, default: str | None = None, *, required: bool = False) -> str:
    val = os.environ.get(name, default)
    if required and not val:
        sys.exit(f"ERROR: required environment variable {name} is not set.")
    return val or ""


APP_URL = _env("NOTICE_APP_URL", required=True)
# Deep link straight to the File Transfer page — skips the whole menu once the
# Okta session is established. Overridable via env if the app path changes.
FT_URL = _env(
    "NOTICE_FT_URL",
    "https://cityofdesototxmunisapp.tylerhost.net/4930prod/munis/gas/app/ua/r/mugwc/sptransf",
)
USERNAME = _env("NOTICE_USERNAME", required=True)
PASSWORD = _env("NOTICE_PASSWORD", required=True)
DOWNLOAD_DIR = Path(_env("NOTICE_DOWNLOAD_DIR", str(PROJECT_ROOT / "paymentus")))
EXPORT_FILENAME = _env("NOTICE_FILENAME", "Notice-Export.xlsx")
HEADLESS = _env("HEADLESS", "1") != "0"
STEP_TIMEOUT_MS = int(_env("NOTICE_TIMEOUT_MS", "60000"))
DL_TIMEOUT_MS = int(_env("NOTICE_DL_TIMEOUT_MS", "300000"))

# A downloaded export smaller than this is almost certainly an error page or a
# truncated file — abort rather than deliver garbage downstream.
MIN_XLSX_BYTES = 100_000


def log(msg: str) -> None:
    print(f"[{datetime.now().isoformat(timespec='seconds')}] {msg}", flush=True)


# ---------------------------------------------------------------------------
# Steps
# ---------------------------------------------------------------------------
def okta_login(page: Page) -> None:
    """Fill the Okta username/password form and submit.

    `APP_URL` (tylerhub.com) redirects to the Okta tenant
    (tyler-cityofdesototx.okta.com). Okta reveals the password field only after
    the username + Next step — hence the two-stage fill (matches the recording).
    """
    log(f"Navigating to {APP_URL}")
    page.goto(APP_URL, wait_until="domcontentloaded")

    page.get_by_role("textbox", name="Username").fill(USERNAME)

    # Okta may be identifier-first (username → Next → password) or show both
    # fields at once. Only click Next if it's actually present.
    next_btn = page.get_by_role("button", name="Next")
    if next_btn.count() > 0 and next_btn.first.is_visible():
        next_btn.first.click()

    page.get_by_role("textbox", name="Password").fill(PASSWORD)
    page.get_by_role("button", name="Sign In").click()

    # Fail fast on a rejected login instead of hanging on the next step.
    try:
        page.wait_for_selector("text=Unable to sign in", timeout=8000)
        shot = DOWNLOAD_DIR / "notice_login_error.png"
        DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(shot), full_page=True)
        sys.exit(
            "ERROR: Okta rejected the login ('Unable to sign in'). Check "
            f"NOTICE_USERNAME / NOTICE_PASSWORD in code/.env. Screenshot: {shot}"
        )
    except PWTimeout:
        pass  # good — no error banner appeared

    # The Tyler SPA polls continuously, so "networkidle" never fires. Instead
    # wait for the redirect off the Okta domain back into the app.
    page.wait_for_url("**tylerhub.com/**", timeout=STEP_TIMEOUT_MS)
    log("Login succeeded; waiting for app menu to render.")


def navigate_and_download(page: Page) -> Download:
    """Deep-link to the File Transfer page, pick the file, download it.

    Once the Okta session is established, navigating straight to FT_URL skips
    the whole menu (System Administration → Miscellaneous Administration →
    File Transfer). Far more robust than clicking through Tyler's SPA menu.
    """
    # 1. Go straight to File Transfer (SSO carries the session).
    log(f"Navigating to File Transfer: {FT_URL}")
    page.goto(FT_URL, wait_until="domcontentloaded")

    # 2. Open the export directory (wait for the SPA page to render).
    page.wait_for_selector("text=Download from export directory", timeout=STEP_TIMEOUT_MS)
    page.get_by_text("Download from export directory").click()

    # 3. The file grid holds ~68 rows and is VIRTUAL-SCROLLED — the target row
    # isn't in the DOM until we surface it. Use the grid's built-in find
    # (Ctrl+F / brow_find icon) to locate + select the fixed filename. This is
    # what makes it work reliably headless, not just headed.
    #
    # Wait on the find button itself (the element we're about to click) rather
    # than the page-title text: "Choose the Exported File" resolves to 3 nodes
    # and the first in DOM order is a hidden template span, so a text-selector
    # wait times out waiting for that hidden node to become visible even though
    # the page rendered fine.
    find_btn = page.locator("[data-gqa-name='brow_find']")
    find_btn.wait_for(state="visible", timeout=STEP_TIMEOUT_MS)
    find_btn.click()
    page.wait_for_timeout(600)
    page.keyboard.type(EXPORT_FILENAME)
    page.wait_for_timeout(400)
    page.keyboard.press("Enter")

    # 4. Double-click the now-surfaced row to start the (slow) download.
    # Double-click = select + Accept, but avoids the Accept button that codegen
    # couldn't capture a stable selector for.
    file_row = page.get_by_text(EXPORT_FILENAME, exact=True)
    file_row.wait_for(timeout=STEP_TIMEOUT_MS)
    log(f"Downloading (double-click): {EXPORT_FILENAME}")
    with page.expect_download(timeout=DL_TIMEOUT_MS) as dl_info:
        file_row.first.dblclick()
    return dl_info.value


def dated_xlsx_name(when: datetime) -> str:
    """Local save name for the download: Notice-Export-MMDDYYYY.xlsx.
    (The file ON the server is always Notice-Export.xlsx — see EXPORT_FILENAME
    used to find it in the grid; we date-stamp only our local copy.)"""
    return f"Notice-Export-{when.strftime('%m%d%Y')}.xlsx"


def save_and_verify(download: Download, when: datetime) -> Path:
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    dest = DOWNLOAD_DIR / dated_xlsx_name(when)
    download.save_as(dest)

    size = dest.stat().st_size
    if size < MIN_XLSX_BYTES:
        sys.exit(
            f"ERROR: downloaded file is only {size} bytes "
            f"(< {MIN_XLSX_BYTES}); treating as a failed export. Not delivering."
        )
    log(f"Saved {dest} ({size:,} bytes)")
    return dest


def download_notice_export(when: datetime | None = None) -> Path:
    """Run the browser flow end-to-end; return the path to the saved .xlsx.

    `when` sets the date stamp on the saved filename (defaults to now); the
    pipeline passes a shared timestamp so the .xlsx and .csv match.
    """
    when = when or datetime.now()
    with sync_playwright() as p:
        # channel="chromium" uses the FULL Chromium build (new headless mode),
        # not the lightweight headless-shell — the Tyler SPA renders blank in
        # the shell but fine here. Works headed and headless. Install with:
        #   python -m playwright install chromium
        browser = p.chromium.launch(headless=HEADLESS, channel="chromium")
        context = browser.new_context(accept_downloads=True)
        context.set_default_timeout(STEP_TIMEOUT_MS)
        page = context.new_page()
        try:
            okta_login(page)
            download = navigate_and_download(page)
            return save_and_verify(download, when)
        except PWTimeout as e:
            # Screenshot the failure state to aid debugging on the headless box.
            shot = DOWNLOAD_DIR / "notice_download_error.png"
            try:
                DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(shot), full_page=True)
                log(f"Timeout — saved screenshot to {shot}")
            except Exception:
                pass
            raise SystemExit(f"ERROR: browser flow timed out: {e}")
        finally:
            context.close()
            browser.close()


def main() -> None:
    path = download_notice_export()
    log(f"DONE: {path}")


if __name__ == "__main__":
    main()
