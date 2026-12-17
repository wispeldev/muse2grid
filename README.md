<div align="center">

<img src="docs/muse2grid-logo.jpg" alt="Muse2Grid Logo" width="112" />

<h1>Muse2Grid</h1>

<p><strong>Two-Way Multi-Account MCP Server, OpenAI-Compatible Local API &amp; Remote PC Bridge for <a href="https://muse.ai/">muse.ai</a></strong></p>

<p>
  <strong>Outbound:</strong> Offload heavy coding, research, image editing, video, and file tasks from Antigravity, Cursor, or Claude Code to up to <strong>6 parallel Muse workers</strong>.<br />
  <strong>Inbound:</strong> Connect web or mobile <code>muse.ai</code> back to your local PC over a 1-click Cloudflare Quick Tunnel with folder sandboxing and live PIN-protected approval.
</p>

<p>
  🌐 <strong>English</strong> · <a href="README.tr.md">Türkçe</a> · <a href="README.zh-CN.md">简体中文</a> · <a href="README.ja.md">日本語</a> · <a href="README.ko.md">한국어</a> · <a href="README.es.md">Español</a>
</p>

<p>
  <a href="https://github.com/wispeldev/muse2grid/releases/latest">Latest Release</a> ·
  <a href="#quick-installation">Quick Start</a> ·
  <a href="#pc-bridge--two-way-remote-muse-connector">PC Bridge</a> ·
  <a href="#faq">FAQ</a> ·
  <a href="CHANGELOG.md">Changelog</a>
</p>

<p>
  <a href="https://github.com/wispeldev/muse2grid/releases"><img src="https://img.shields.io/github/v/release/wispeldev/muse2grid?style=flat-square&color=6366f1" alt="Latest Release" /></a>
  <a href="https://github.com/wispeldev/muse2grid/stargazers"><img src="https://img.shields.io/github/stars/wispeldev/muse2grid?style=flat-square&color=f59e0b" alt="GitHub Stars" /></a>
  <a href="https://github.com/wispeldev/muse2grid/releases"><img src="https://img.shields.io/github/downloads/wispeldev/muse2grid/total?style=flat-square&color=10b981" alt="Total Downloads" /></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.10%2B-3776ab?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+" /></a>
  <a href="tray_rs/"><img src="https://img.shields.io/badge/Rust-Tray%20App-dea584?style=flat-square&logo=rust&logoColor=black" alt="Rust Tray App" /></a>
  <a href="https://modelcontextprotocol.io/"><img src="https://img.shields.io/badge/MCP-6x%20Parallel-10b981?style=flat-square" alt="MCP 6x Parallel" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-f59e0b?style=flat-square" alt="MIT License" /></a>
</p>

</div>

![Muse2Grid Banner](docs/muse2grid-banner.jpg)

## Security & Privacy Boundaries

- **100% Local / Zero Relay:** Runs entirely on your own machine (`127.0.0.1:18610`) with your own Muse accounts — no third-party SaaS backend, telemetry, or credential relay.
- **Hard-Blocked Secrets & Folder Sandbox:** PC Bridge only accesses explicitly allow-listed folders (`allowed_dirs`); path traversal (`../`) and sensitive files (`.env`, `accounts.json`, `pc_bridge.json`, `bridge_handoffs.json`, SSH keys, `.pem`/`.key`, `*cookie*`) are hard-blocked at the engine level.
- **Live & Mobile PIN `/approval` + L1 Kill Switch:** Every `write_file`, `run_command`, and `dispatch_agent_task` call pauses for real-time operator approval in the Web Console or standalone PIN-protected mobile `/approval` page, backed by a 1-click **L1 Emergency Stop** kill switch.
- **Open-Source MIT + GitHub Actions SHA-256 & VirusTotal:** `muse2grid_tray.exe` is compiled transparently on GitHub Actions from [`tray_rs/`](tray_rs/) with published `SHA256SUMS.txt` and VirusTotal scan links on every release.

---

## Interface Preview

<table>
  <tr>
    <td align="center" width="33%">
      <a href="docs/preview-pool.png"><img src="docs/preview-pool.png" alt="Account Pool" width="100%" /></a><br />
      <sub><strong>Account Pool</strong> — Live sessions, Safe Quota Guard, Cooldown &amp; 30/30 VIP reserve</sub>
    </td>
    <td align="center" width="33%">
      <a href="docs/preview-bridge.png"><img src="docs/preview-bridge.png" alt="PC Bridge" width="100%" /></a><br />
      <sub><strong>PC Bridge</strong> — Cloudflare Quick Tunnel, isolated tokens &amp; live approval queue</sub>
    </td>
    <td align="center" width="33%">
      <a href="docs/preview-playground.png"><img src="docs/preview-playground.png" alt="API Playground" width="100%" /></a><br />
      <sub><strong>API Playground</strong> — Test Chat, Image &amp; Video endpoints directly against your pool</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="33%">
      <a href="docs/preview-tasks.png"><img src="docs/preview-tasks.png" alt="Queue &amp; Tasks" width="100%" /></a><br />
      <sub><strong>Queue &amp; Tasks</strong> — Real-time parallel queue strip &amp; searchable task history</sub>
    </td>
    <td align="center" width="33%">
      <a href="docs/preview-media.png"><img src="docs/preview-media.png" alt="Media &amp; Files" width="100%" /></a><br />
      <sub><strong>Media &amp; Files</strong> — Saved images, videos &amp; generated workspace files gallery</sub>
    </td>
    <td align="center" width="33%">
      <a href="docs/preview-approval-mobile.png"><img src="docs/preview-approval-mobile.png" alt="Mobile /approval" height="240" /></a><br />
      <sub><strong>Mobile <code>/approval</code></strong> — PIN-protected phone approval &amp; L1 Kill Switch</sub>
    </td>
  </tr>
</table>

> *All screenshots above use 100% anonymized demo data (`example.com` accounts, sample project paths, and mock tunnel URLs).*

---

### Why Muse2Grid?
- **Save IDE / Agent Tokens:** Offload bulk code generation, research, image/video creation, and file synthesis to your own Muse account pool — outputs are written directly to disk so your main agent stays lean.
- **True 6x Parallelism & Safe Quota Guard:** Run up to 6 Muse accounts simultaneously with automatic cooldown rotation, **5%–100% Safe Quota Guard** (default 80%), and randomized **25–30 min** keep-alive.
- **Zero-Clutter Native Control:** Includes an Obsidian-themed 6-language Web Console (English, Türkçe, 简体中文, 日本語, 한국어 & Español) and a ~300 KB native **Rust** Windows system tray controller (0 MB Chrome RAM when stopped).

```mermaid
flowchart LR
    A["AI Editor<br/>(Antigravity / Cursor / Claude Code)"] -->|"MCP (stdio) / OpenAI API"| B["Muse2Grid<br/>(6x Parallel Router)"]
    B -->|"Safe Quota Guard &<br/>25-30m Keep-Alive"| C["Account Pool<br/>(Headless Chrome CDP)"]
    C --> D["muse.ai<br/>(Chat · Image · Video · Files)"]
    B -->|"Direct Disk Write +<br/>syntax_ok Metadata"| E["Your Project Folder"]
```

---

## Part 1 — MCP Server (Antigravity / Cursor / Claude Code)

Muse2Grid ships a native Python MCP server (`mcp_server.py`) designed for **parallel execution and token efficiency**: long code outputs and workspace files are written directly to disk and auto-verified (`syntax_ok`, `defs`, JSON/ZIP checks) so your main coding agent receives compact metadata instead of burning thousands of context tokens.

### MCP Tools Reference

| Tool | Purpose | Key Capabilities |
|---|---|---|
| `muse_chat` | Text, code, web search, vision, and file generation | Single or **up to 6 parallel workers** (`prompts=[...]`), smart `input_paths` (line slicing `file.py:10-50`, inline text, native image/PDF/code upload), zero-copy `download_dir` + safe `extract_zip`, `save_path` with automatic Python `compile()` / JSON verification |
| `muse_image` | Image generation & editing | Generate 1–4 images or up to 8 parallel prompts (`prompts=[...]`); edit existing images via `reference_paths` (e.g., background removal, restyling); saves directly to `save_path` |
| `muse_video` | Video generation with audio | Asynchronous `16:9` / `9:16` video generation with optional `reference_paths`; non-blocking task ID polling via `muse_task` |
| `muse_status` | Pool & queue health check | Returns active/runnable/cooldown/VIP counts, concurrency limit (6), weekly guard threshold, and recent media |
| `muse_task` | Long-running task polling | Polls one or more chat/image/video tasks safely under MCP host timeouts and saves completed outputs to disk |

### Supported File Uploads & Downloads (`muse_chat`)

| Direction | Supported Formats | Limits & Notes |
|---|---|---|
| **Upload (`input_paths`)** | Images (`.png`, `.jpg`, `.webp`, `.gif`, `.heic`, `.avif`), Docs (`.pdf`, `.doc`, `.docx`), Video (`.mp4`, `.mov`, `.webm`), 80+ code/text extensions | Up to **10 files**, **40 MiB/file**, **PDF ≤ 9 pages**, **Video ≤ 120s**; line slicing supported (`path/to/file.py:10-80`) |
| **Download (`download_dir`)** | Any workspace file card generated by Muse (`.zip`, `.pdf`, `.docx`, `.xlsx`, `.pptx`, `.py`, `.json`, `.csv`, audio, images) | Zero-copy move directly into your project folder + safe `extract_zip=true` (Zip Slip & Zip Bomb protected) |

### Verified Live Test Results

Measured on a real local Windows 11 host (headless Chrome, 8-account pool, `muse2grid v2.0.0`):

| Test Scenario | Tool | Result | Measured Time | Verified Output |
|---|---|---|---|---|
| **4-Worker Parallel Batch** (code slice + vision + ZIP download/extract + 159-line Python module to disk) | `muse_chat` (`max_parallel=4`) | **4 / 4 PASS** | **1m 35s** | `calc.py` (`fib(10)=55`), `meta.json`, `rate_limiter.py` (`syntax_ok: true`, self-test `EXIT=0`) |
| **Live Web Search** (latest stable Rust & Python versions with sources) | `muse_chat` | **PASS** | **39s** | Accurate current versions + official release links |
| **Image Vision Upload** (`input_paths`) | `muse_chat` | **PASS** | **35s** | Read icon glyph, colors, and label verbatim |
| **Text-to-Image Generation** (1600×1600 PNG) | `muse_image` | **PASS** | **42s** | 1600×1600 photorealistic PNG (1.1 MB) saved to disk |
| **Reference Image Editing** (background removal on cold tab) | `muse_image` (`reference_paths`) | **PASS** | **46s** | Clean 1600×1600 isolated PNG (112 KB) |
| **System Footprint** (Rust Tray idle / stopped) | `muse2grid_tray.exe` | **PASS** | Instant | ~300 KB binary, ~12 MB tray RAM, **0 MB Chrome RAM** when stopped |

### Connect MCP to Your Editor

Copy [mcp_config.example.json](mcp_config.example.json) into your editor's `mcp_config.json`:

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

**Example natural-language prompts** *(once MCP is connected, your agent already knows all tool schemas — no technical flags needed)*:
- *"Using Muse2Grid MCP, generate 4 minimalist product hero images in 16:9 and save them into `assets/`."*
- *"Use Muse2Grid MCP to write the parser, validator, and unit tests in parallel directly to disk."*
- *"Use Muse2Grid MCP to remove the background from `logo.png` and save the result as `logo_clean.png`."*

---

## PC Bridge — Two-Way Remote Muse Connector

Muse2Grid works **both ways**:
- **Outbound (Local Agents → Muse Pool):** Your local IDE/agent (Antigravity, Cursor, Claude Code) offloads heavy tasks to up to 6 parallel Muse workers.
- **Inbound (Remote / Mobile Muse → Local PC):** Connect `muse.ai` (on web or mobile) back to your local PC over a Streamable HTTP MCP endpoint (`/mcp/bridge`, isolated `m2g_br_...` Bearer tokens) to inspect files, propose edits, run commands, or queue tasks for your local coding agent — even away from your desk.

### Key Security & Workflow Controls
- **1-Click Cloudflare Quick Tunnel:** Install and toggle a temporary `*.trycloudflare.com` HTTPS tunnel directly from the Web Console (**PC Bridge** tab) — no port forwarding or static IP required.
- **Strict Folder & Secret Sandbox:** Explicitly allow-listed directories only (`allowed_dirs`); path traversal (`../`) and sensitive files (`.env`, `accounts.json`, `pc_bridge.json`, `bridge_handoffs.json`, SSH keys, `.pem`/`.key`, `*cookie*`) are hard-blocked at the engine level.
- **Live Approval & Mobile PIN `/approval` Page:** Sensitive tools (`write_file`, `run_command`, `dispatch_agent_task`) pause for real-time operator approval (with optional timed grants for file/command bursts). Enable the standalone PIN-protected mobile `/approval` page (`404` when disabled or no PIN set) to approve or reject from your phone.
- **L1 Emergency Kill Switch:** One click (in the Web Console or mobile `/approval` page) immediately stops the Cloudflare tunnel, disables PC Bridge, clears active grants/sessions, and rejects all pending requests.
- **Agent Task Inbox (`dispatch_agent_task` / `get_agent_task`):** Queue structured tasks from remote Muse straight into `data/bridge_tasks.json` for your local agent (e.g. Antigravity / Cursor) to pick up and report back results & diff summaries.
- **Cross-Account Session Handoff (`save_handoff` / `load_handoff`):** Save structured progress snapshots (`project_key`, `summary`, `next_steps`, `active_files`) in internal bridge metadata (`data/bridge_handoffs.json`) without interactive prompts, so a fresh Muse account can instantly resume work when the previous account hits its quota.

---

## Part 2 — Installation, Web Console & Windows Tray

### Prerequisites

- **Python 3.10+**
- **Chrome, Chromium, or Edge** installed locally (used via CDP; override path with `MUSE2API_CHROMIUM` in `.env` if needed)
- **Optional:** `ffmpeg` in PATH for video thumbnails
- **Network:** If `muse.ai` is region-restricted in your country, connect via VPN or configure a per-account HTTP/SOCKS5 proxy in **Account Pool**.

### Quick Installation

```bash
git clone https://github.com/wispeldev/muse2grid.git
cd muse2grid
```

- **Windows (PowerShell — One-Click):**
  ```powershell
  .\setup.ps1
  ```
- **macOS / Linux (One-Click):**
  ```bash
  chmod +x setup.sh && ./setup.sh
  ```

The setup script creates `.venv`, installs `requirements.txt` + `requirements-mcp.txt`, and generates `.env` with a strong random `m2a_...` API Key.

---

### Web Console & Step-by-Step Usage

#### 1. Start the Server
- **Windows Tray (No Terminal):** Download `muse2grid_tray.exe` from [GitHub Releases](https://github.com/wispeldev/muse2grid/releases), place it inside your `muse2grid/` folder, and double-click it. Click the dark **M** icon in your taskbar tray:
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

#### 2. Sign In & Add Your First Muse Account
1. Open `http://127.0.0.1:18610/admin` and save your `MUSE2API_KEY` from `.env`.
2. Sign in to [muse.ai](https://muse.ai/) in your browser using any email provider.
3. Import your session cookie:
   - **Browser Extension (1-click):** Open `chrome://extensions` (or `edge://extensions`), enable **Developer mode**, click **Load unpacked**, and select `extension/`. Click the extension icon on `muse.ai`, enter `http://127.0.0.1:18610` and your `m2a_...` API Key, and click **Read and import**.
   - **Manual Paste:** Click **+ Add Account** in **Account Pool**, paste `hatch_sess=...` (or bulk `label | hatch_sess=...` one per line), and click **Import accounts**.

#### 3. Configure Safe Quota Guard & Keep-Alive
Click **Pool Settings** in **Account Pool**:
- **Safe Quota Guard:** Enabled by default at **80%** (configurable from **5% to 100%**, or toggle OFF). Automatically moves accounts reaching the threshold to **Cooldown** to protect non-expiring bonus tokens, and restores them once weekly quota resets.
- **Auto Keep-Alive:** Refreshes each active account independently at a **random minute and random second every 25–30 minutes** to avoid fixed-interval patterns.

#### 4. Playground, Output Folder, Queue & One-Click Updates
- **API Playground:** Expand **Chat & Files**, **Image Generation**, or **Video Generation** and pick any **Output folder** via **Browse** (synced across Playground, Media & Files, and Settings).
- **Queue & Tasks:** Monitor queued and running jobs live in the Active Queue strip.
- **Sidebar Updates:** Use the bottom-left **App Update** card (auto-checks GitHub on launch) and **Extension** card (downloads `.zip` + opens the 3-step reload guide).

![Muse2Grid How To Guide](docs/preview-howto.png)

---

## Security & Transparency (Windows Tray Binary)

- **Transparent CI Builds:** `muse2grid_tray.exe` is never committed manually. Every release binary is compiled directly on GitHub Actions (`windows-latest`) from [`tray_rs/`](tray_rs/) via [`.github/workflows/release.yml`](.github/workflows/release.yml).
- **SHA-256 & VirusTotal Verification:** Every GitHub Release automatically publishes `SHA256SUMS.txt` alongside `muse2grid_tray.exe` and submits the binary to **VirusTotal**, embedding the direct scan report link in the release notes.
  ```powershell
  Get-FileHash .\muse2grid_tray.exe -Algorithm SHA256
  ```
- **SmartScreen Note:** Because `muse2grid_tray.exe` is an unsigned open-source Rust binary, Windows SmartScreen may show an "Unknown publisher" prompt on first launch. Verify the SHA-256 hash against the Release or compile it locally with `cd tray_rs && cargo build --release --locked`.

---

## FAQ

- **How does Safe Quota Guard protect my 1B bonus tokens?**
  Muse2Grid reads each account's live weekly free-tier percentage and automatically parks accounts in **Cooldown** once they hit your threshold (default **80%**, tunable from 5% to 100%). That prevents burning non-expiring bonus tokens and automatically restores the account after the weekly reset.
- **Can I use a VPN or per-account proxies?**
  Yes. Muse2Grid works with a system VPN (with `NO_PROXY` automatically excluding `127.0.0.1` so local CDP never breaks) or individual HTTP/SOCKS5 proxies configured per account in **Account Pool → Proxy**.
- **Why does Windows Defender or VirusTotal sometimes flag `muse2grid_tray.exe`?**
  `muse2grid_tray.exe` is an unsigned open-source Rust executable without a paid EV code-signing certificate, which can trigger heuristic warnings on SmartScreen or niche AV engines. Every release binary is built cleanly on GitHub Actions with `SHA256SUMS.txt` and VirusTotal links, or you can build it locally with `cargo build --release --locked`.
- **How does Cross-Account Session Handoff work in PC Bridge?**
  When a remote Muse account nears its limit, it calls `save_handoff` to store a structured snapshot (`project_key`, `summary`, `next_steps`, `active_files`) in local bridge metadata (`data/bridge_handoffs.json`). Open a fresh Muse account, connect the same bridge, and call `load_handoff` to resume immediately with full context.
- **Does Muse2Grid run on macOS and Linux?**
  Yes. The FastAPI backend, Web Console, MCP server, and PC Bridge all run natively on Windows, macOS, and Linux via `./setup.sh` and `uvicorn`. Only the optional system-tray wrapper (`muse2grid_tray.exe`) is Windows-specific.

---

## Troubleshooting

- **`401 Invalid or missing API key`:** Ensure the key entered in the console matches `MUSE2API_KEY` in `.env`.
- **Browser fails to launch:** Set `MUSE2API_CHROMIUM` in `.env` to your Chrome/Chromium/Edge path.
- **Region / network timeouts:** Connect to a VPN or set a per-account HTTP/SOCKS5 proxy in **Account Pool → Proxy**.
- **Extension not updating after download:** Chrome does not auto-reload unpacked extensions; open `chrome://extensions` and click **Reload (↻)**.

## Disclaimer

Muse2Grid is an independent, unofficial open-source project and is not affiliated with, endorsed by, or sponsored by Meta or `muse.ai`. Use responsibly in accordance with the target service's terms.

## License

MIT License — see [LICENSE](LICENSE).
