# Muse2Grid One-Click Setup (Windows PowerShell)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host "=== Muse2Grid Setup (Windows) ===" -ForegroundColor Green

$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) {
    Write-Host "Error: Python 3.10+ not found in PATH. Install from https://www.python.org/downloads/" -ForegroundColor Red
    exit 1
}

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "Creating virtual environment (.venv)..."
    & python -m venv .venv
}

Write-Host "Installing dependencies..."
& .\.venv\Scripts\python.exe -m pip install --upgrade pip --quiet
& .\.venv\Scripts\pip.exe install -r requirements.txt -r requirements-mcp.txt --quiet

if (-not (Test-Path ".env")) {
    $bytes = New-Object byte[] 24
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $key = "m2a_" + ([System.BitConverter]::ToString($bytes) -replace '-', '').ToLower()
    $tpl = Get-Content ".env.example" -Raw
    $tpl = $tpl -replace "m2a_change_me_to_a_strong_secret_key", $key
    Set-Content -Path ".env" -Value $tpl -Encoding UTF8
    Write-Host "Created .env with a newly generated API Key: $key" -ForegroundColor Cyan
} else {
    Write-Host ".env already exists (kept unchanged)." -ForegroundColor Yellow
}

Write-Host ""
Write-Host "Setup complete!" -ForegroundColor Green
Write-Host "Start server: .\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 18610"
Write-Host "Dashboard:    http://127.0.0.1:18610/admin"
