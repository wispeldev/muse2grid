# Security Policy

## Supported Versions

| Version | Supported |
|---|---|
| `2.0.x` (latest `main`) | :white_check_mark: |
| `< 2.0.0` | :x: |

## Reporting a Vulnerability

Please **do not** open a public GitHub Issue for security vulnerabilities, credential leaks, or remote code execution bugs.

Instead, report vulnerabilities privately using **GitHub Security Advisories**:
1. Go to the **Security** tab of `wispeldev/muse2grid`.
2. Click **Report a vulnerability** and provide reproduction steps, affected files, and impact.

We aim to acknowledge reports within 48 hours and release a fix promptly.

## Binary & Release Verification

- **Transparent CI Builds:** `muse2grid_tray.exe` is never committed manually. Official binaries are compiled directly on GitHub Actions (`windows-latest`) from [`tray_rs/`](tray_rs/) via [`.github/workflows/release.yml`](.github/workflows/release.yml).
- **SHA-256 & VirusTotal:** Every release includes `SHA256SUMS.txt` and a VirusTotal scan link. Verify locally before running:
  ```powershell
  Get-FileHash .\muse2grid_tray.exe -Algorithm SHA256
  ```
- **Unsigned Rust False Positives:** Because `muse2grid_tray.exe` is an unsigned open-source binary, 1–2 heuristic/AI AV engines may flag it. You can inspect `tray_rs/src/main.rs` and compile it yourself with `cargo build --release --locked`.

## User Credential Safety

- Never share your `.env` file, `MUSE2API_KEY`, or `hatch_sess` cookies in issues, logs, or pull requests.
- Keep `MUSE2API_HOST` bound to `127.0.0.1` unless you intentionally place Muse2Grid behind a secured reverse proxy.
