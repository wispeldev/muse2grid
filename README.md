# Muse2Grid

Local OpenAI-compatible API server, multi-account pool, and MCP server for **muse.ai** — built for AI coding editors (Antigravity, Cursor, Claude Code) and local automation workflows.

![Muse2Grid API Playground](docs/preview-playground.png)

## Key Features

- **Multi-Account Pool & Parallel Grid:** Run up to **6 parallel Muse workers** with fair rotation, automatic keep-alive, per-account proxy support, and weekly quota cooldown protection.
- **Native MCP Server (`mcp_server.py`):**
  - `muse_chat` — single or parallel batch execution (up to 6 workers), smart `input_paths` (line slicing `file.py:10-50`, inline text, native image/PDF/code upload), and zero-copy `download_dir` + safe `extract_zip` with automatic syntax/file verification.
  - `muse_image` & `muse_video` — image and asynchronous video generation saved directly to disk.
  - `muse_status` & `muse_task` — pool health checks and long-running task polling.
- **Lightweight Web Console (`/admin`):**
  - **Account Pool:** Add (single/batch cookie), test, enable/disable, or delete accounts.
  - **Queue & Tasks:** Live active queue monitor plus searchable task history.
  - **Media & Files:** Browse, filter (`Video`, `Image`, `Files`), preview, and manage outputs.
  - **API Playground:** Collapsible panels for **Chat & Files**, **Image Generation**, and **Video Generation**.
  - **Custom Output Folder:** Pick any folder on disk from Playground, Media & Files, or Settings.
  - **How To Guide & EN/TR UI:** Built-in visual 4-step guide with English default and full Turkish support.
- **Native Rust System Tray (`tray_rs/`):** Optional ~300 KB zero-terminal Windows tray controller with Headless (Low RAM) and Visible modes, compiled transparently via GitHub Actions on release tags.

![Muse2Grid Visual How To Guide](docs/preview-howto.png)

## Prerequisites

- **Python 3.10+**
- **Chrome, Chromium, or Edge** installed locally (used via CDP; override path with `MUSE2API_CHROMIUM` if needed)
- **Optional:** `ffmpeg` in PATH for video thumbnails
- **Network:** If `muse.ai` is region-restricted in your country, connect via VPN or configure a per-account proxy in **Account Pool**.

## Quick Start

### Option A — One-Click Setup (Recommended)

```bash
git clone https://github.com/wispeldev/muse2grid.git
cd muse2grid
```

- **Windows (PowerShell):**
  ```powershell
  .\setup.ps1
  ```
- **macOS / Linux:**
  ```bash
  chmod +x setup.sh && ./setup.sh
  ```

The setup script creates `.venv`, installs dependencies, generates `.env` with a strong random `m2a_...` API Key, and prints the start command.

### Option B — Manual Setup

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS / Linux: source .venv/bin/activate
pip install -r requirements.txt -r requirements-mcp.txt
cp .env.example .env
# Edit .env and set MUSE2API_KEY
```

### Start the Server

```bash
# Windows
.\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 18610

# macOS / Linux
.venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 18610
```

Open `http://127.0.0.1:18610/admin`, enter your `MUSE2API_KEY`, and add your first `muse.ai` session cookie using the bundled Chrome extension (`extension/`) or by pasting `hatch_sess=...` in **Account Pool**.

## Connecting MCP (Antigravity / Cursor / Claude Code)

See [mcp_config.example.json](mcp_config.example.json) for a ready-to-use template:

```json
{
  "mcpServers": {
    "muse": {
      "command": "/path/to/muse2grid/.venv/bin/python",
      "args": ["-u", "/path/to/muse2grid/mcp_server.py"],
      "env": {
        "MUSE2API_URL": "http://127.0.0.1:18610",
        "MUSE2API_HOME": "/path/to/muse2grid",
        "PYTHONUTF8": "1",
        "PYTHONUNBUFFERED": "1",
        "NO_PROXY": "127.0.0.1,localhost,::1"
      }
    }
  }
}
```
*(On Windows, use `C:\\PATH\\TO\\muse2grid\\.venv\\Scripts\\python.exe`.)*

## Windows System Tray (Optional)

Download the pre-built `muse2grid_tray.exe` from [GitHub Releases](https://github.com/wispeldev/muse2grid/releases) (compiled directly by GitHub Actions from `tray_rs/`) or build it locally:

```bash
cd tray_rs
cargo build --release --locked
```

## License

MIT License — see [LICENSE](LICENSE).
