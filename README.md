# Muse2Grid

Local OpenAI-compatible API server, multi-account pool, and MCP server for **muse.ai** — built for AI coding editors (Antigravity, Cursor, Claude Code) and local automation workflows.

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
- **Native Rust System Tray (`tray_rs/`):** Optional ~300 KB zero-terminal Windows tray controller with Headless (Low RAM) and Visible modes. Compiled transparently via GitHub Actions on release tags.

## Quick Start

### 1. Install Dependencies

```bash
git clone https://github.com/wispeldev/muse2grid.git
cd muse2grid
python -m venv .venv

# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt -r requirements-mcp.txt
```

### 2. Configure `.env`

```bash
cp .env.example .env
# Edit .env and set your MUSE2API_KEY
```

### 3. Start the Server

```bash
python -m uvicorn app:app --host 127.0.0.1 --port 18610
```

Open `http://127.0.0.1:18610/admin`, enter your `MUSE2API_KEY`, and add your first `muse.ai` session cookie (either via the included Chrome extension in `extension/` or by pasting `hatch_sess=...` in **Account Pool**).

## Connecting MCP (Antigravity / Cursor / Claude Code)

Add `muse` to your editor's MCP configuration (`mcp_config.json`):

```json
{
  "mcpServers": {
    "muse": {
      "command": "/path/to/muse2grid/.venv/Scripts/python.exe",
      "args": ["/path/to/muse2grid/mcp_server.py"]
    }
  }
}
```

## Windows System Tray (Optional)

You can download `muse2grid_tray.exe` from GitHub Releases (built automatically by `.github/workflows/release.yml`) or compile it yourself:

```bash
cd tray_rs
cargo build --release
cp target/release/muse2grid_tray.exe ..
```

## License

MIT License — see [LICENSE](LICENSE).
