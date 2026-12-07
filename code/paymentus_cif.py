"""Extract and schedule the 36-column DeSoto CIF independently of Notice Export."""

import argparse
import codecs
import csv
import hashlib
import json
import os
from collections import Counter
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
import shutil
import subprocess
import tempfile
import time as clock


ROOT = Path(__file__).resolve().parent.parent
SHARE = Path(r"\\forty2\Paymentus\data\output")
HEADERS = (
    "Account Number", "Invoice Number", "Amount Due", "Amount Past Due", "Due Date",
    "Authentication Token1", "Authentication Token2", "Authentication Token3", "Segment",
    "First Name", "Middle Name", "Last Name", "Email", "Phone Number", "Day Ext",
    "Evening Phone", "Evening Ext", "Address Line 1", "Address Line 2", "City", "State",
    "Zip Code", "Country", "Paper Suppressed", "Days Past Due", "Min Amount", "Max Amount",
    "Max Posting Date", "Max Posting Date2", "Web Channel Block", "AD Channel Block",
    "Mobile Channel Block", "IVR Channel Block", "Payment Type", "Delinquent", "Security Token",
)


def read_rows(output):
    records = {}
    expected = None
    with output.open(encoding="utf-16") as stream:
        for line in stream:
            if not line.strip() or line.strip() == (
                "Warning: Null value is eliminated by an aggregate or other SET operation."
            ):
                continue
            if expected is not None:
                raise ValueError("Unexpected SQL output after completion marker")
            try:
                record = json.loads(line, parse_float=Decimal)
            except json.JSONDecodeError:
                raise ValueError("Invalid SQL result; refusing a partial CIF") from None
            if set(record) == {"row_count"}:
                expected = record["row_count"]
                continue
            key = record["Account"], str(record["CustomerId"])
            if key in records:
                raise ValueError("Duplicate account/customer pair in Munis extract")
            records[key] = record
    if not records or expected != len(records):
        raise ValueError("Empty or incomplete Munis extract")
    return records


def read_sql_password(path):
    content = path.read_bytes()
    if content.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        password = content.decode("utf-16")
    else:
        try:
            password = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            password = content.decode("cp1252")
    password = password.rstrip("\r\n")
    if not password or any(char in password for char in "\r\n\0"):
        raise ValueError("The SQL password file must contain one nonempty password line")
    return password


def extract(output):
    env = os.environ.copy()
    if password_file := env.pop("CIF_SQL_PASSWORD_FILE", None):
        try:
            env["SQLCMDPASSWORD"] = read_sql_password(Path(password_file))
        except UnicodeError:
            raise ValueError("Save the SQL password file as UTF-8, UTF-16 with BOM, or Windows-1252") from None
    if not env.get("SQLCMDPASSWORD"):
        raise ValueError("Set CIF_SQL_PASSWORD_FILE or SQLCMDPASSWORD")
    cmd = [
        env.get("CIF_SQLCMD", "sqlcmd.exe"),
        "-S", env.get("CIF_SQL_SERVER", "tcp:cityofdesototxmunisdb.tylerhost.net,1433"),
        "-d", env.get("CIF_SQL_DATABASE", "mun4930prod"),
        "-U", env["CIF_SQL_USER"], "-N", "-b", "-l", "15", "-t", "240",
        "-w", "65535", "-y", "0", "-u", "-i", str(Path(__file__).with_suffix(".sql")),
        "-o", str(output),
    ]
    if env.get("CIF_SQL_TRUST_CERTIFICATE") == "1":
        cmd.append("-C")
    result = subprocess.run(cmd, env=env, capture_output=True, timeout=300)
    if result.returncode:
        diagnostics = (result.stderr.decode("utf-8", errors="replace"),
                       result.stdout.decode("utf-8", errors="replace"),
                       output.read_text(encoding="utf-16", errors="replace") if output.exists() else "")
        lines = []
        for diagnostic in diagnostics:
            for line in diagnostic.splitlines():
                line = line.strip()
                if line.startswith(("Sqlcmd:", "Msg ")):
                    safe = line.replace(env["SQLCMDPASSWORD"], "[REDACTED]")
                    if safe not in lines:
                        lines.append(safe)
        detail = "\n".join(lines[:8]) or "No sqlcmd diagnostic captured."
        raise RuntimeError(f"sqlcmd exited {result.returncode}.\n{detail}")
    return read_rows(output)


def run_hook(script):
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-File", script],
        capture_output=True, timeout=180,
    )
    if result.returncode:
        raise RuntimeError(f"VPN hook exited {result.returncode}; check the Windows F5 configuration")


def pull(output):
    connect = os.environ.get("CIF_VPN_CONNECT")
    disconnect = os.environ.get("CIF_VPN_DISCONNECT")
    if bool(connect) != bool(disconnect):
        raise ValueError("Configure both F5 hooks, or neither when Munis is already reachable")
    if not connect:
        return extract(output)
    try:
        run_hook(connect)
        return extract(output)
    finally:
        run_hook(disconnect)


def fields(row):
    def field(key):
        return str(row.get(key) or "").strip()

    def join(*keys):
        return " ".join(filter(None, map(field, keys)))

    current = row["LatestNet"]
    total = row["NetBalance"]
    draft = max(Decimal("0.00"), current + row["Credits"] - min(current, 0))
    if draft > max(total, 0):
        raise ValueError("AutoPay amount exceeds Munis net balance")
    values = {
        0: row["Account"], 2: f"{draft:.2f}", 3: f"{total:.2f}",
        4: date.fromisoformat(row["DueDate"]).strftime("%m%d%Y"), 5: str(row["CustomerId"]),
        9: join("LastName", "FirstName", "MiddleName") or field("PrimaryName"),
        12: field("Email"), 13: "".join(c for c in field("Phone") if c in "0123456789"),
        17: "  ".join(filter(None, (join("StreetNumber", "NumberSuffix"),
                                  join("PreDirection", "Street", "StreetType", "PostDirection")))),
        18: join("UnitType", "UnitNumber"), 19: field("ServiceCity"), 20: field("ServiceState"),
        21: "".join(c for c in field("ServiceZip") if c in "0123456789")[:5],
    }
    return [values.get(index, "") for index in range(len(HEADERS))]


def write_csv(records, output):
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="", dir=output.parent,
                                     suffix=".part", delete=False) as handle:
        staged = Path(handle.name)
        try:
            writer = csv.writer(handle)
            writer.writerow(HEADERS)
            writer.writerows(fields(row) for _, row in sorted(records.items()))
            handle.close()
            staged.replace(output)
        finally:
            handle.close()
            staged.unlink(missing_ok=True)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def publish(source, receipt):
    if os.name != "nt":
        raise RuntimeError("Publishing requires Windows non-overwriting rename semantics")
    target = SHARE / source.name
    if target.exists():
        raise FileExistsError("Today's filename already exists in the Paymentus pickup folder")
    with tempfile.NamedTemporaryFile(dir=SHARE, suffix=".part", delete=False) as handle:
        staged = Path(handle.name)
    try:
        checksum = digest(source)
        shutil.copyfile(source, staged)
        if digest(staged) != checksum:
            raise OSError("Paymentus share staging checksum mismatch")
        # Persist before renaming. If interrupted here, reconcile with the
        # pickup job before retrying because it may already have moved the file.
        with receipt.open("x", encoding="ascii") as handle:
            handle.write(checksum + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        staged.rename(target)
    finally:
        staged.unlink(missing_ok=True)


def run(publish_to_share):
    directory = ROOT / "paymentus" / "cif"
    directory.mkdir(parents=True, exist_ok=True)
    output = directory / f"Notice-Export-{date.today():%m%d%Y}.csv"
    receipt = output.with_suffix(".delivery-attempt")
    if publish_to_share and receipt.exists():
        raise FileExistsError("Delivery was already attempted today; check the pickup history")
    with tempfile.TemporaryDirectory(dir=directory) as folder:
        records = pull(Path(folder) / "munis.jsonl")
        generated = Path(folder) / output.name
        write_csv(records, generated)
        counts = Counter((r["NetBalance"] > 0) - (r["NetBalance"] < 0) for r in records.values())
        print(f"{output.name}: {len(records):,} rows, {counts[-1]:,} credit, {counts[0]:,} zero", flush=True)
        if publish_to_share:
            publish(generated, receipt)
            print(f"Published {output.name} to Paymentus pickup", flush=True)
        generated.replace(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publish", action="store_true", help="Deliver to the Paymentus pickup share")
    parser.add_argument("--at", type=time.fromisoformat, metavar="HH:MM",
                        help="Run daily at this Windows local time under NSSM")
    args = parser.parse_args()
    if args.at is None:
        run(args.publish)
        return
    if args.at.tzinfo is not None:
        parser.error("--at must be a Windows local time without an offset")
    while True:
        now = datetime.now()
        scheduled = datetime.combine(now.date(), args.at)
        if scheduled <= now:
            scheduled += timedelta(days=1)
        print(f"Next CIF run: {scheduled:%Y-%m-%d %H:%M:%S} local", flush=True)
        while (remaining := (scheduled - datetime.now()).total_seconds()) > 0:
            clock.sleep(min(remaining, 30))
        try:
            run(args.publish)
        except Exception as exc:
            print(f"CIF failed: {exc}", flush=True)


if __name__ == "__main__":
    main()
