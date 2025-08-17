1) Prereqs (Windows)
Python 3.10+ installed and on PATH

PowerShell: Windows PowerShell (5.1) is built-in; if you have PowerShell 7 (pwsh) it’ll prefer that automatically.

Optional for packaging: PyInstaller

2) Set up the project
powershell
Copy
Edit
# In PowerShell
mkdir ITTroubleshooter
cd ITTroubleshooter

# Create & activate venv
py -3 -m venv .venv
. .\.venv\Scripts\Activate.ps1

# Install deps
pip install PyQt6 pyinstaller
Download the canvas file content (named “IT Troubleshooter App (Python, PyQt6)”) into main.py in this folder.

3) Run it locally
powershell
Copy
Edit
python main.py
What you get:

Left (console): search box, your registered .ps1 scripts, add/edit/remove, args field, run/stop, “restart as Admin (UAC)” option, and a small “keep-open” delay.

Right (terminal): live, streaming stdout/stderr (copy/save log buttons). A second tab gives you an interactive PowerShell session (start/stop + input line).

All script entries & logs live under:

matlab
Copy
Edit
%USERPROFILE%\.it_troubleshooter\
  data\scripts.json
  logs\*.log
4) Add a script & run it
Click Add Script → pick your .ps1.

Give it a friendly Name, optional Description, and Default Args.

Select it in the list → optionally override args → Run Selected.

Watch output in the right panel; copy or save logs when done.

Example test script
Save this as C:\tools\QuickCheck.ps1 and register it:

powershell
Copy
Edit
param(
  [string]$Target = "8.8.8.8"
)

Write-Host "===== Network Quick Check ====="
Write-Host "Time: $(Get-Date)"
Write-Host "Pinging $Target ..."
Test-Connection -ComputerName $Target -Count 2 -Quiet | ForEach-Object {
  if ($_){ Write-Host "Ping OK" } else { Write-Host "Ping FAIL" }
}

Write-Host "`nAdapters:"
Get-NetAdapter | Select-Object Name, Status, MacAddress | Format-Table -AutoSize

Write-Host "`nIP Config:"
Get-NetIPConfiguration | Format-Table -AutoSize
Run it with:

Default: no args (pings 8.8.8.8)

Override args: -Target 1.1.1.1

5) Running as Admin (for scripts needing elevation)
Some troubleshooting cmdlets require admin rights. Use the Admin menu → Restart as Administrator… (or the checkbox on the left). The app relaunches with UAC so subsequent runs have elevated privileges.

Note: Elevation applies to the whole app (simplest, most reliable way). Per-script selective elevation is more complex; this design avoids fragile workarounds.

6) Packaging to an .exe
From the venv, in your project folder:

powershell
Copy
Edit
pyinstaller --name "IT Troubleshooter" --noconsole --onefile main.py
Your executable will be at dist\IT Troubleshooter.exe.

Tips:

Add an icon: --icon .\app.ico

If you want to ship a default scripts.json, put it in a known writable place (this app already uses the user profile folder).

Test the packaged app in a fresh Windows VM if you can.

7) How it works (quick tour)
Qt Splitter layout → left scripts panel, right tabbed output.

Script catalog → JSON file; add/edit/remove UI updates it.

Running → uses QProcess to start pwsh (preferred) or powershell.exe with:

-NoLogo, -NonInteractive, and Windows PowerShell adds -NoProfile -ExecutionPolicy Bypass (so you don’t have to change machine policy).

Streaming output → stdout/stderr merged into a read-only terminal widget; mirrored to a timestamped log file.

Interactive tab → starts a long-running PowerShell process; you send commands via the input line.

8) Safe use & guardrails
Only run scripts you trust. The app makes running scripts easier; it doesn’t sandbox them.

Keep your scripts in a version-controlled repo; review before distribution.

Consider code-signing your packaged .exe for enterprise deployment.

9) Handy extensions (add when ready)
Script categories/tags and folders in the left panel.

Parameters form per script (typed inputs instead of a single args string).

Result artifacts: auto-attach logs or ZIP files to a helpdesk ticket.

Built-in library of common checks (DNS, proxy, Windows Update, services, drivers).

Telemetry (opt-in) to see which scripts fix issues most often.

Dark/Light theme toggle is already included in the View menu.

10) Troubleshooting the tool itself
If nothing appears in the terminal, confirm pwsh or powershell.exe is on PATH.

If scripts fail on policy, verify the app is passing -ExecutionPolicy Bypass (it does) or try with Admin.

If a script needs interactive prompts, prefer the Interactive PowerShell tab or modify the script to be non-interactive.

If you want me to tailor this for your exact helpdesk workflows (e.g., preloaded script library, forms for parameters, or integration with your ticketing system), say the word and I’ll adjust the app scaffolding to match.





You said:
