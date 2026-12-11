# Muse2Grid

Local OpenAI-compatible API server, multi-account pool, and MCP server for **muse.ai** — built for AI coding editors (Antigravity, Cursor, Claude Code) and local automation workflows.

![Muse2Grid Account Pool](docs/preview-pool.png)

## Key Features

- **Multi-Account Pool & Parallel Grid:** Run up to **6 parallel Muse workers** with fair rotation, per-account proxy support, **Safe Quota Guard** (on/off toggle, 5%–100% threshold, default 80%), and **per-account randomized 25–30 min keep-alive** (random minute and second every cycle).
- **Native MCP Server (`mcp_server.py`):**
  - `muse_chat` — single or parallel batch execution (up to 6 workers), smart `input_paths` (line slicing `file.py:10-50`, inline text, native image/PDF/code upload), and zero-copy `download_dir` + safe `extract_zip` with automatic syntax/file verification.
  - `muse_image` & `muse_video` — image generation/editing (with reference image upload) and asynchronous video generation saved directly to disk.
  - `muse_status` & `muse_task` — pool health checks and long-running task polling.
- **Clean Web Console (`/admin`):**
  - **Account Pool:** Collapsible `+ Add Account` drawer, `Pool Settings` (Safe Quota Guard + Auto Keep-Alive), zero-account onboarding, and on-demand Live Activity Log.
  - **Queue & Tasks:** Live active queue monitor plus searchable task history.
  - **Media & Files:** Browse, filter (`Video`, `Image`, `Files`), preview, and manage outputs.
  - **API Playground:** Collapsible panels for **Chat & Files**, **Image Generation**, and **Video Generation** with a shared **Output Folder** picker.
  - **Sidebar One-Click Updates:** Bottom-left **App Update** (auto-checks GitHub on launch) and **Extension** update cards with a 3-step reload guide.
  - **Bilingual UI:** English default with full Turkish (`TR`) support.
- **Native Rust System Tray (`tray_rs/`):** ~300 KB zero-terminal Windows tray controller, built transparently on GitHub Actions with `SHA256SUMS.txt` and VirusTotal scan reports.

![Muse2Grid API Playground](docs/preview-playground.png)

---

## Prerequisites

- **Python 3.10+**
- **Chrome, Chromium, or Edge** installed locally (used via CDP; override path with `MUSE2API_CHROMIUM` in `.env` if needed)
- **Optional:** `ffmpeg` in PATH for video thumbnails
- **Network:** If `muse.ai` is region-restricted in your country, connect via VPN or configure a per-account proxy in **Account Pool**.

---

## Installation

```bash
git clone https://github.com/wispeldev/muse2grid.git
cd muse2grid
```

### Option A — One-Click Setup (Recommended)

- **Windows (PowerShell):**
  ```powershell
  .\setup.ps1
  ```
- **macOS / Linux:**
  ```bash
  chmod +x setup.sh && ./setup.sh
  ```

The script creates `.venv`, installs `requirements.txt` + `requirements-mcp.txt`, and generates `.env` with a strong random `m2a_...` API Key.

### Option B — Manual Setup

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS / Linux: source .venv/bin/activate
pip install -r requirements.txt -r requirements-mcp.txt
cp .env.example .env
# Edit .env and set MUSE2API_KEY
```

---

## Step-by-Step Usage Guide

![Muse2Grid How To Guide](docs/preview-howto.png)

### Step 1 — Start the Server

- **Windows (Recommended — No Terminal):** Download `muse2grid_tray.exe` from [GitHub Releases](https://github.com/wispeldev/muse2grid/releases), place it in your `muse2grid/` folder, and double-click it. Click the dark **M** icon in your system tray:
  - `1) Start in Background (Low RAM)` — starts headless Chrome silently.
  - `2) Open Panel + Start in Background` — starts headless mode and opens the web console.
  - `3) Visible Browser Mode (High RAM)` — opens the live browser window for debugging.
  - `4) Stop Panel and Server` — shuts down both the server and Chrome cleanly (0 MB RAM).
  - `5) Session Logs` — opens the session log viewer.
  - `6) Quit` — stops the server and exits the tray icon.
- **Terminal (Windows / macOS / Linux):**
  ```bash
  # Windows
  .\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 18610

  # macOS / Linux
  .venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 18610
  ```

### Step 2 — Sign In & Add Your First Muse Account

1. Open `http://127.0.0.1:18610/admin` in your browser.
2. Paste your `MUSE2API_KEY` (from `.env`, starting with `m2a_`) into the top-right box and click **Save**.
3. Sign in to [muse.ai](https://muse.ai/) in your browser using any email provider.
4. Import your session cookie using either method:
   - **Browser Extension (1-click):** Open `chrome://extensions` (or `edge://extensions`), enable **Developer mode**, click **Load unpacked**, and select the `extension/` folder. Click the extension icon on `muse.ai`, enter `http://127.0.0.1:18610` and your `m2a_...` API Key, and click **Read and import**.
   - **Manual Paste:** In **Account Pool**, click **+ Add Account**, paste `hatch_sess=...` (or bulk `label | hatch_sess=...` one per line), and click **Import accounts**.

### Step 3 — Configure Safe Quota Guard & Keep-Alive

Click **Pool Settings** in **Account Pool**:
- **Safe Quota Guard:** Enabled by default at **80%** (configurable from **5% to 100%**, or toggle OFF). When an account reaches your weekly limit, it automatically moves to **Cooldown** to preserve non-expiring bonus tokens and returns to the Active Pool once the weekly quota resets.
- **Auto Keep-Alive:** Automatically refreshes each active account independently at a **random minute and random second every 25–30 minutes** to avoid robotic fixed-interval patterns.

### Step 4 — Test in API Playground & Choose Your Output Folder

1. Open **API Playground** and pick your **Output folder** (click **Browse** on Windows or paste any path and click **Save**).
2. Expand any of the 3 panels:
   - **Chat & Files:** Send prompts and optionally save any files Muse creates directly into your output folder.
   - **Image Generation:** Generate images and preview/download them automatically.
   - **Video Generation:** Submit async video jobs and track live progress in **Queue & Tasks**.
3. Every saved image, video, and downloaded file appears in **Media & Files** (filterable by `Video`, `Image`, `Files`).

### Step 5 — Connect MCP (Antigravity / Cursor / Claude Code)

Copy [mcp_config.example.json](mcp_config.example.json) into your editor's MCP settings (`mcp_config.json`):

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

Once connected, your AI agent can run:
- `muse_chat(prompts=[...], max_parallel=6)` — fan out up to 6 parallel coding/research tasks.
- `muse_chat(input_paths=["src/app.py:1-120", "mockup.png"], download_dir="...", extract_zip=True)` — upload code slices/images/PDFs and download Muse-generated workspace files straight to your project.
- `muse_image(prompt="...", reference_paths=["logo.png"], save_path="out.png")` — generate or edit images with reference uploads.
- `muse_video(prompt="...", aspect_ratio="16:9", save_path="clip.mp4")` — generate videos with audio.

### Step 6 — Updating Muse2Grid & Extension

Look at the bottom-left corner of the sidebar:
- **App Update:** Automatically checks GitHub when you open the dashboard. Click **Update** to pull the latest version (you will be warned before the server and dashboard restart).
- **Extension:** Click **Update Extension** to download the latest `muse2grid-extension.zip`, extract it over your `extension/` folder, and click **Reload (↻)** in `chrome://extensions`.

---

## Security & Transparency (Windows Tray Binary)

- **100% Open Source & Transparent CI:** `muse2grid_tray.exe` is **never** committed manually to the repository. Every release binary is compiled directly on GitHub Actions (`windows-latest`) from [`tray_rs/`](tray_rs/) via [`.github/workflows/release.yml`](.github/workflows/release.yml).
- **SHA-256 & VirusTotal Verification:** Every GitHub Release automatically publishes `SHA256SUMS.txt` alongside `muse2grid_tray.exe` and submits the binary to **VirusTotal**, including the direct scan report link in the release notes.
  ```powershell
  Get-FileHash .\muse2grid_tray.exe -Algorithm SHA256
  ```
- **SmartScreen Note:** Because `muse2grid_tray.exe` is an unsigned open-source binary, Windows SmartScreen may show an "Unknown publisher" prompt on first launch. You can verify the SHA-256 hash against the Release or compile it yourself in 10 seconds with `cd tray_rs && cargo build --release --locked`.

---

## Troubleshooting

- **`401 Invalid or missing API key`:** Make sure the key in the top-right box matches `MUSE2API_KEY` in `.env`.
- **Browser fails to launch:** Set `MUSE2API_CHROMIUM` in `.env` to your Chrome/Chromium/Edge executable path.
- **Region / network timeouts:** Connect to a VPN or set a per-account HTTP/SOCKS5 proxy inside **Account Pool → Proxy**.
- **Extension not updating after download:** Chrome does not auto-reload unpacked extensions; open `chrome://extensions` and click **Reload (↻)**.

## License

MIT License — see [LICENSE](LICENSE).
