#!/usr/bin/env python3
"""Format the Paymentus Bill Notice Excel export into a Paymentus-ready CSV.

Transforms applied (data rows only — row 1 headers pass through):
  - Columns AB-AE (Due Date 1-4): rendered as MMDDYYYY
  - Columns G-S (amounts):       written as plain numbers
  - Column Y (Zip):              cleaned to the first 5 digits

Output filename drops the "Bill_" prefix and the " (N)" duplicate suffix
(Paymentus rejects filenames containing "bill"), and the extension is .csv.
"""
import csv
import re
import sys
from datetime import datetime
from pathlib import Path

from openpyxl import load_workbook

DATE_COLS = (28, 29, 30, 31)          # AB, AC, AD, AE
NUMERIC_COLS = tuple(range(7, 20))    # G through S
ZIP_COL = 25                          # Y


def format_date(value):
    # Slashed MM/DD/YYYY, e.g. May 14 2026 -> "05/14/2026".
    # Matches the format Desoto's manual upload used (which Paymentus accepts),
    # NOT the MMDDYYYY in the written spec.
    if value in (None, ""):
        return ""
    if isinstance(value, datetime):
        return value.strftime("%m/%d/%Y")
    return str(value)


def format_numeric(value):
    # Fixed 2-decimal, e.g. 0 -> "0.00", 354.9 -> "354.90". Matches the
    # working manual upload; Paymentus rejects the trimmed integer form.
    if value in (None, ""):
        return ""
    if isinstance(value, (int, float)):
        return f"{value:.2f}"
    s = str(value).strip()
    try:
        return f"{float(s):.2f}"
    except ValueError:
        return s


def clean_zip(value):
    if value is None:
        return "", False
    s = str(value).strip()
    if s == "":
        return "", False
    digits = re.sub(r"\D", "", s)
    cleaned = digits[:5]
    return cleaned, cleaned != s


def output_name(input_path: Path) -> str:
    stem = input_path.stem
    stem = re.sub(r"^Bill[_\s]*", "", stem, flags=re.IGNORECASE)
    stem = re.sub(r"\s*\(\d+\)\s*$", "", stem)
    return f"{stem}.csv"


def process(input_path: Path, output_dir: Path, out_path: Path | None = None) -> Path:
    wb = load_workbook(input_path, read_only=True, data_only=True)
    ws = wb.active
    # Caller may pass an explicit output path (e.g. a date-stamped name);
    # otherwise derive it from the input stem.
    out_path = out_path or (output_dir / output_name(input_path))

    zip_changes: list[tuple[int, str, str]] = []
    rows_written = 0

    # Write cp1252/ANSI (not UTF-8): the source contains non-breaking spaces
    # (0xA0); UTF-8 encodes them as 0xC2 0xA0, injecting a stray "Â" that
    # corrupts records on import. The working manual upload was cp1252.
    with open(out_path, "w", newline="", encoding="cp1252") as f:
        writer = csv.writer(f)
        for r, row in enumerate(ws.iter_rows(values_only=True), start=1):
            if r == 1:
                writer.writerow(["" if c is None else str(c) for c in row])
                continue

            out = list(row)
            for col in NUMERIC_COLS:
                i = col - 1
                if i < len(out):
                    out[i] = format_numeric(out[i])
            for col in DATE_COLS:
                i = col - 1
                if i < len(out):
                    out[i] = format_date(out[i])

            zi = ZIP_COL - 1
            if zi < len(out):
                original = out[zi]
                cleaned, changed = clean_zip(original)
                out[zi] = cleaned
                if changed and original not in (None, ""):
                    zip_changes.append((r, str(original), cleaned))

            writer.writerow(["" if c is None else c for c in out])
            rows_written += 1

    print(f"Input : {input_path}")
    print(f"Output: {out_path}")
    print(f"Data rows written: {rows_written}")
    if zip_changes:
        print(f"\nZip codes cleaned: {len(zip_changes)}")
        for r, orig, cleaned in zip_changes[:25]:
            print(f"  row {r}: {orig!r} -> {cleaned!r}")
        if len(zip_changes) > 25:
            print(f"  ... and {len(zip_changes) - 25} more")
    else:
        print("\nZip codes cleaned: 0 (all values were already 5 digits)")
    return out_path


def main():
    if len(sys.argv) > 1:
        input_path = Path(sys.argv[1])
    else:
        candidates = sorted(Path("paymentus").glob("Bill_Notice_Export_*.xlsx"))
        if not candidates:
            print("Usage: python code/paymentus_bill_notice_format.py <input.xlsx>")
            sys.exit(1)
        input_path = candidates[-1]

    output_dir = Path("paymentus/output")
    output_dir.mkdir(parents=True, exist_ok=True)
    process(input_path, output_dir)


if __name__ == "__main__":
    main()
