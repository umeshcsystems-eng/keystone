# Job Watch's nightly run (Step 8.5). Schedule it once with Windows Task Scheduler:
#   schtasks /Create /SC DAILY /ST 06:30 /TN "Keystone Job Watch" `
#     /TR "powershell -NoProfile -ExecutionPolicy Bypass -File C:\Users\umesh\Projects\keystone\scripts\jobwatch_nightly.ps1"
# The scheduler only sees environment variables saved for your user (setx), not ones set in one window.
Set-Location (Join-Path $PSScriptRoot "..")
& .\.venv\Scripts\python.exe -m jobwatch nightly
exit $LASTEXITCODE
