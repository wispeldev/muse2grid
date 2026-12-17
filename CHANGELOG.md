# Changelog

All notable changes to **Muse2Grid** are documented in this file.

## [2.2.1] - 2026-12-17

### Added
- **6-Language Full Support (`English · Türkçe · 简体中文 · 日本語 · 한국어 · Español`):** Added complete Japanese (`i18n-ja.js`), Korean (`i18n-ko.js`), and Spanish (`i18n-es.js`) translation packs to the Web Console (`admin.html`), the Chrome Cookie Importer extension (`extension/popup.html` & `popup.js`), and cross-linked localized READMEs (`README.ja.md`, `README.ko.md`, `README.es.md`).
- **Upgraded README Showcase:** Added custom Muse2Grid brand assets (`docs/muse2grid-logo.jpg`, `docs/muse2grid-banner.jpg`), Security & Privacy Boundaries table, 3×2 anonymized v2.2 UI gallery (`docs/preview-*.png`), and an expanded FAQ across all 6 READMEs.

### Fixed
- **100% i18n Key Parity:** Patched 15 missing translation keys (`t(...)` and HTML attributes) in the existing Turkish (`i18n-tr.js`) and Simplified Chinese (`i18n-zh.js`) packs so all 5 translation packs match **802 dictionary keys + 22 HTML blocks + 60 regex patterns** with zero gaps.

---

## [2.2.0] - 2026-12-17

### Added
- **PC Bridge — Two-Way Remote Muse Connector (`pc_bridge.py`):** Streamable HTTP MCP server at `/mcp/bridge` (strictly isolated `m2g_br_...` Bearer tokens) allowing remote/mobile `muse.ai` sessions to connect back to your local PC across 9 MCP tools (`list_allowed_dirs`, `list_files`, `read_file`, `write_file`, `run_command`, `dispatch_agent_task`, `get_agent_task`, `save_handoff`, `load_handoff`).
- **1-Click Cloudflare Quick Tunnel:** Download, start, and stop a `*.trycloudflare.com` HTTPS tunnel directly from the Web Console with zero port-forwarding required.
- **Strict Folder & Secret Sandbox:** Allow-listed directories (`allowed_dirs`) with path-traversal protection and engine-level hard-blocking of `.env`, `accounts.json`, `pc_bridge.json`, `bridge_handoffs.json`, SSH keys, `.pem`/`.key`, and `*cookie*` files.
- **Live Approval Queue & Mobile PIN `/approval` Page:** Real-time operator approval for `write_file`, `run_command`, and `dispatch_agent_task` (plus optional timed grants), alongside an optional PIN-protected standalone mobile `/approval` page (`404` when disabled or unconfigured).
- **L1 Emergency Kill Switch (`POST /admin/bridge/kill` & `/approval/api/kill`):** Instantly stops the Cloudflare tunnel, disables PC Bridge, clears active grants/sessions, and rejects all pending approvals.
- **Agent Task Inbox & Audit Log:** Structured remote-to-local task inbox (`data/bridge_tasks.json`) and append-only audit trail (`data/bridge_audit.jsonl`).
- **Cross-Account Session Handoff (`save_handoff` / `load_handoff` + `/admin/bridge/handoffs`):** Persist structured project snapshots (`summary`, `next_steps`, `active_files`) in `data/bridge_handoffs.json` so a fresh Muse account can immediately resume work when the previous account hits its quota.
- **Full EN / TR / 简体中文 PC Bridge UI & Docs:** Complete Web Console PC Bridge tab and trilingual README sections (`README.md`, `README.tr.md`, `README.zh-CN.md`).

---

## [2.1.0] - 2026-12-12

### Added
- **One-Click "Open in Chrome" (`POST /admin/accounts/{aid}/open-browser`):** Launch any account in an isolated, visible Chrome window (`data/manual_profiles/<id>`) with its `muse.ai` session cookies and per-account proxy pre-loaded — without disturbing the headless server or your personal browser profile.
- **Full Trilingual Support (English · Türkçe · 简体中文):** Complete Simplified Chinese (`zh-CN`) translation for the Obsidian Web Console, Chrome Cookie Importer extension (`EN / TR / 中文`), and trilingual README (`README.md`, `README.tr.md`, `README.zh-CN.md`).
- **100-Item MCP Batch Queue:** Raised `muse_chat` `prompts` / `prompts_file` queue cap from 20 to **100 items** with compact pending summaries (showing active workers + `queued_hidden` count) to drastically reduce multi-turn agent token usage.
- **GitHub Community Standards & Transparent Security:** Added `CODE_OF_CONDUCT.md`, `CONTRIBUTING.md`, `SECURITY.md`, Issue/PR templates, and automated `SHA256SUMS.txt` + VirusTotal scanning in GitHub Actions Releases.

### Fixed
- **Video Thumbnail Card Capture (`engine.py`):** Fixed `muse.ai` video outputs rendered as clickable `0:05` / `0:10` thumbnail cards (`hatch-chat-attachment-presentation-video`) by clicking into the lightbox viewer to extract the full-resolution MP4 blob directly, with an automatic top-right `...` → `Save` download fallback.
- **MCP Default Polling Timeouts (`mcp_server.py`):** Increased default `wait_seconds` (`muse_image`: `45s → 120s`, `muse_chat` & `muse_task`: `120s → 150s`) to eliminate unnecessary polling turns.
- **GitHub Actions Release Workflow (`.github/workflows/release.yml`):** Moved `VT_API_KEY` check inside the PowerShell step to prevent workflow validation errors.

---

## [2.0.0] - 2026-12-10

### Added
- **Muse2Grid Launch:** Multi-account OpenAI-compatible Local API, 6x parallel MCP Server (`muse_chat`, `muse_image`, `muse_video`, `muse_status`, `muse_task`), Obsidian Web Console, Chrome Cookie Importer extension, and ~300 KB native Rust Windows system tray (`0 MB` Chrome RAM when stopped).
- **Safe Quota Guard (5%–100%, default 80%) & Randomized Keep-Alive (25–30 min):** Automatic cooldown rotation to protect bonus tokens and per-account randomized keep-alive intervals.
- **Custom Output Folder & Zero-Copy File Delivery:** Direct disk saves for code (`syntax_ok` via `ast.parse` + `compile()`), images, videos, and workspace files (`download_dir` + safe `extract_zip`).
