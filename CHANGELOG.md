# Changelog

All notable changes to **Muse2Grid** are documented in this file.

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
