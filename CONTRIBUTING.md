# Contributing to Muse2Grid

Thank you for your interest in contributing to **Muse2Grid**! Bug reports, translations, documentation improvements, and pull requests are all welcome.

## Development Setup

1. Fork and clone the repository:
   ```bash
   git clone https://github.com/wispeldev/muse2grid.git
   cd muse2grid
   ```
2. Run the setup script for your platform:
   - **Windows:** `.\setup.ps1`
   - **macOS / Linux:** `chmod +x setup.sh && ./setup.sh`
3. Start the local server:
   ```bash
   .venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 18610
   ```

## Editing the Web Console (`web/` → `admin.html`)

The Web Console is built from modular source files under `web/` (`index.html`, `partials/`, `js/`, `styles/`). After editing any file under `web/`, rebuild the bundled `admin.html`:

```bash
python tools/build_admin.py
```

### Adding or Updating Translations
- Default language is **English (`en`)**.
- Translations live in `web/js/i18n-tr.js` (Turkish) and `web/js/i18n-zh.js` (Simplified Chinese).
- Keep technical terms (`API`, `Cookie`, `Proxy`, `MCP`, `JSON`, `Muse2Grid`) intact and validate JS syntax with `node --check`.

## Building the Windows Rust Tray (`tray_rs/`)

Requires a stable Rust toolchain (`rustup`):
```bash
cd tray_rs
cargo build --release --locked
```
*(Do not commit compiled `.exe` binaries to Git — releases are built transparently via GitHub Actions.)*

## Pull Request Guidelines

- Keep PRs focused on a single feature, fix, or translation.
- Never commit `.env`, `data/`, session cookies, API keys, or personal paths.
- Run syntax checks (`python -m py_compile app.py engine.py store.py mcp_server.py`) before submitting.
- Update `README.md` (and `README.tr.md` / `README.zh-CN.md` if applicable) when adding user-facing features.
