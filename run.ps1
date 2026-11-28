# Run SAARTHI on this PC.   powershell -ExecutionPolicy Bypass -File .\run.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (-not (Test-Path .env)) {
    Copy-Item .env.example .env
    Write-Host "Created .env - open it in Notepad, paste your OpenRouter key and a passcode, save, then run this again." -ForegroundColor Yellow
    notepad .env
    exit 0
}
if (-not (Test-Path .venv)) { py -3.12 -m venv .venv }
.\.venv\Scripts\python.exe -m pip install -q -r requirements.txt
Write-Host "SAARTHI is starting at http://localhost:8000  (Ctrl+C to stop)" -ForegroundColor Cyan
Start-Process "http://localhost:8000"
.\.venv\Scripts\python.exe -m uvicorn app:app --port 8000
