#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"
echo "=== Muse2Grid Setup (macOS / Linux) ==="

if ! command -v python3 >/dev/null 2>&1; then
  echo "Error: python3 (3.10+) is required." >&2
  exit 1
fi

if [ ! -x ".venv/bin/python" ]; then
  echo "Creating virtual environment (.venv)..."
  python3 -m venv .venv
fi

echo "Installing dependencies..."
.venv/bin/python -m pip install --upgrade pip --quiet
.venv/bin/pip install -r requirements.txt -r requirements-mcp.txt --quiet

if [ ! -f ".env" ]; then
  KEY="m2a_$(.venv/bin/python -c 'import secrets; print(secrets.token_hex(24))')"
  sed "s/m2a_change_me_to_a_strong_secret_key/${KEY}/g" .env.example > .env
  echo "Created .env with a newly generated API Key: ${KEY}"
else
  echo ".env already exists (kept unchanged)."
fi

echo ""
echo "Setup complete!"
echo "Start server: .venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 18610"
echo "Dashboard:    http://127.0.0.1:18610/admin"
