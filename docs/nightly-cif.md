# Nightly DeSoto CIF on Windows

The separate job runs `code\paymentus_cif.py` with the existing Windows Python. It produces the 36-column CIF used for December 2, with the credit-adjusted AutoPay amount in C and the signed total in D. A run without options writes only to `paymentus\cif`. Publishing writes `Notice-Export-MMDDYYYY.csv` to `\\forty2\Paymentus\data\output`.

## Verify network access and credentials

In PowerShell on the City server, start with these checks under the intended service account.

```powershell
Get-Command sqlcmd.exe
Test-NetConnection cityofdesototxmunisdb.tylerhost.net -Port 1433
Test-Path '\\forty2\Paymentus\data\output'
```

Use Microsoft ODBC sqlcmd. Configure `CIF_SQL_USER` and `CIF_SQL_PASSWORD_FILE` as environment variables for the CIF service. Store only the SQL password in the UTF-8 password file and restrict its Windows ACL to the service identity and administrators. Configure `CIF_SQLCMD` with the full executable path if it is outside the service's PATH. TLS certificate verification is on by default. `CIF_SQL_TRUST_CERTIFICATE=1` matches the existing Mac command's compatibility setting when the City authorizes it.

If Munis is already reachable under the service identity after a reboot, use that route. If it requires the Tyler F5 tunnel to `ward.tylerhost.net`, configure `CIF_VPN_CONNECT` and `CIF_VPN_DISCONNECT` with absolute paths to Windows PowerShell scripts for the approved F5 client and authentication method. The connect script should return success only after TCP 1433 is reachable. The disconnect script should release the connection created by the connect script and handle a partially established tunnel. Confirm both scripts can run unattended under the service identity and that the City SMB connection works after disconnect. The Mac OpenConnect command is a reference for the gateway and protocol. The Windows F5 client, authentication setup and service-session behavior still need verification on the server. [F5 Edge Client for Windows](https://techdocs.f5.com/en-us/edge-client-7-1-8/big-ip-access-policy-manager-edge-client-and-application-configuration-7-1-8/big-ip-edge-client-for-windows.html)

## Test locally on the Windows server

```powershell
Set-Location C:\automation\desoto-notice-automation
.\.venv\Scripts\python.exe .\code\paymentus_cif.py
```

Review the local CSV and the row counts. Confirm the Paymentus pickup recognizes the 36-column CIF and picks up only completed CSV files. Confirm which job owns the daily filename before enabling delivery. The existing Notice Export service targets the same share and filename pattern, so coordinate the cutover if it is still delivering there. The new script rejects a file already present at the destination and records delivery attempts locally because the pickup may move the delivered file.

## Schedule under NSSM

Use a separate NSSM service on this server. Its existing deployment notes record that Task Scheduler registration was denied. Set the Windows local run time to precede the City's pickup. The example below uses 22:00 and runs in local-only mode for verification.

```powershell
$proj = 'C:\automation\desoto-notice-automation'
$nssm = 'C:\automation\nssm.exe'
$log = Join-Path $proj 'paymentus\logs'
New-Item -ItemType Directory -Force $log | Out-Null
& $nssm install DesotoPaymentusCIF "$proj\.venv\Scripts\python.exe" "$proj\code\paymentus_cif.py" --at 22:00
& $nssm set DesotoPaymentusCIF AppDirectory $proj
& $nssm set DesotoPaymentusCIF Start SERVICE_AUTO_START
& $nssm set DesotoPaymentusCIF AppStdout "$log\cif_stdout.log"
& $nssm set DesotoPaymentusCIF AppStderr "$log\cif_stderr.log"
```

In Services, set the CIF service's Log On account to the authorized City domain service identity with write access to the share. The existing Notice Export uses `ISNTDOMAIN\ERPRemote`. Set the CIF environment values in NSSM's Environment tab. After the local-only test, VPN validation, and pickup cutover are complete, append `--publish` to the CIF service's Arguments and start or restart `DesotoPaymentusCIF`. Verify its log, today's file or pickup history, and service restart after a reboot.

The job verifies the staged share copy before publishing the final name. If publication is interrupted and a `.delivery-attempt` marker remains under `paymentus\cif`, check the City pickup history before clearing that marker for a retry.
