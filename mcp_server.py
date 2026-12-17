"""Antigravity MCP server for local Muse2Grid multi-account pool.

Stdio JSON-RPC transport (FastMCP v1). All diagnostics go to stderr only.
"""
from __future__ import annotations

import ast
import asyncio
import base64
import csv
import json
import logging
import mimetypes
import os
import re
import shutil
import struct
import sys
import time
import uuid
import zipfile
import zlib
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import httpx
from mcp.server.fastmcp import Context, FastMCP

# Ensure localhost bypasses any Windows VPN system proxy.
for _np in ("NO_PROXY", "no_proxy"):
    _cur = [p.strip() for p in os.environ.get(_np, "").split(",") if p.strip()]
    for _h in ("127.0.0.1", "localhost", "::1"):
        if _h not in _cur:
            _cur.append(_h)
    os.environ[_np] = ",".join(_cur)

logging.basicConfig(
    level=logging.WARNING,
    format="%(asctime)s [muse-mcp] %(levelname)s: %(message)s",
    stream=sys.stderr,
)
log = logging.getLogger("muse-mcp")

MUSE2API_URL = os.environ.get("MUSE2API_URL", "http://127.0.0.1:18610").rstrip("/")
MUSE2API_HOME = Path(os.environ.get("MUSE2API_HOME", str(Path(__file__).resolve().parent)))
def _resolve_media_dir() -> Path:
    env_out = os.environ.get("MUSE2API_OUTPUT_DIR", "").strip()
    if env_out:
        return Path(os.path.expanduser(env_out)).resolve()
    pref = MUSE2API_HOME / "data" / "output_dir.txt"
    if pref.is_file():
        try:
            val = pref.read_text(encoding="utf-8").strip()
            if val:
                return Path(os.path.expanduser(val)).resolve()
        except OSError:
            pass
    return MUSE2API_HOME / "data" / "media"


MEDIA_DIR = _resolve_media_dir()
OUTPUTS_DIR = MUSE2API_HOME / "data" / "outputs"
PENDING_TASKS_FILE = MUSE2API_HOME / "data" / "mcp_pending_tasks.json"

# Match engine.py real reference limits.
MAX_REF_FILES = 10
MAX_REF_FILE_BYTES = 40 * 1024 * 1024
MAX_REF_TOTAL_BYTES = 100 * 1024 * 1024

# Safe disk-read limits for muse_chat text inputs.
MAX_TEXT_FILE_BYTES = 256 * 1024
MAX_TEXT_TOTAL_BYTES = 512 * 1024

ALLOWED_REF_MIMES = {
    "image/png", "image/jpeg", "image/webp", "image/gif", "image/bmp", "image/avif",
    "video/mp4", "video/webm", "video/quicktime", "video/x-m4v",
    "audio/mpeg", "audio/mp3", "audio/wav", "audio/x-wav", "audio/ogg",
    "audio/webm", "audio/mp4", "audio/m4a", "audio/x-m4a", "audio/flac", "audio/aac",
    "application/pdf", "text/plain", "text/markdown", "text/csv", "application/json",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}

EXT_MIME_FALLBACK = {
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".webp": "image/webp", ".gif": "image/gif", ".bmp": "image/bmp", ".avif": "image/avif",
    ".mp4": "video/mp4", ".webm": "video/webm", ".mov": "video/quicktime", ".m4v": "video/mp4",
    ".mp3": "audio/mpeg", ".wav": "audio/wav", ".ogg": "audio/ogg",
    ".m4a": "audio/mp4", ".flac": "audio/flac", ".aac": "audio/aac",
    ".pdf": "application/pdf", ".txt": "text/plain", ".md": "text/markdown",
    ".csv": "text/csv", ".json": "application/json",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}

INSTRUCTIONS = (
    "Local Muse2Grid MCP (multi-account free Meta Muse pool; concurrency=6, e.g. 4+2 across projects). Token & file rules:\n"
    "1. INPUTS (never read_file just to paste into prompt — pass input_paths directly): "
    "code/text <=64KB or line slices ('path.py:120-260') inject inline fast; >64KB code/CSV/JSON and images(PNG/JPG/WEBP/GIF/HEIC/AVIF), PDF(<=9 pages), DOC/DOCX, video(MP4/MOV/WEBM/3GP <=120s) upload natively (max 10 files, <=40MB each). "
    "Unsupported for upload (.xlsx/.pptx/.zip/.blend/.sqlite or >9-page PDF): convert to CSV/text or summarize inline instead.\n"
    "2. OUTPUTS (choose wisely): "
    "For single code/text/analysis use direct=True + save_path (3x faster, skips VM; always let Muse use ```lang fences, save_path auto-strips them and returns syntax_ok). "
    "For real deliverable files (PDF, DOCX, XLSX, PPTX, multi-file ZIP, audio) use direct=False + absolute download_dir (optional extract_zip=True); MCP saves files to disk and returns only compact metadata (path/size/syntax_ok/preview) so zero file content enters context.\n"
    "3. PARALLELISM: Up to 6 simultaneous Muse accounts (use 4 in one project if another needs 2). Call muse_chat ONCE with prompts=[...] or prompts_file (up to 100 queued items processed at max_parallel=4..6) and save_path per item, or muse_image ONCE with prompts=[...]. Never split into tiny 4-item waves or issue multiple wait_seconds>0 calls in one turn.\n"
    "4. POLLING & TIMEOUTS: Hard host MCP timeout is 180s; wait_seconds caps at 150s (defaults: chat=150s, image=120s, task=150s). Never rapid-poll muse_task with small wait_seconds — batch jobs with save_path and let wait_seconds finish internally; only if still running, wait via schedule (60s chat/image, 120s video), then call muse_task(wait_seconds=150) once.\n"
    "5. Do NOT read_file generated images or syntax_ok=True code unless visual QA or targeted edits are needed.\n"
    "6. If retryable is false (server_offline, no_runnable_accounts, content_refused), stop and inform the user in one sentence."
)

mcp = FastMCP("muse", instructions=INSTRUCTIONS)

_cached_env_key: str | None = None
_CHAT_TASKS: dict[str, dict[str, Any]] = {}


def _dump(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def _trunc(text: Any, limit: int = 200) -> str:
    s = str(text or "").strip().replace("\r\n", " ").replace("\n", " ")
    return s if len(s) <= limit else s[: limit - 1] + "…"


def _read_dotenv() -> dict[str, str]:
    out: dict[str, str] = {}
    env_path = MUSE2API_HOME / ".env"
    if not env_path.is_file():
        return out
    try:
        for line in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
            s = line.strip()
            if not s or s.startswith("#") or "=" not in s:
                continue
            k, v = s.split("=", 1)
            k = k.strip()
            v = v.strip().strip("'\"")
            if k:
                out[k] = v
    except OSError as exc:
        log.warning("Failed to read .env: %s", exc)
    return out


def _get_api_key(force_reload: bool = False) -> str:
    global _cached_env_key
    env_val = os.environ.get("MUSE2API_KEY", "").strip()
    if env_val and not force_reload:
        return env_val
    if force_reload or _cached_env_key is None:
        _cached_env_key = _read_dotenv().get("MUSE2API_KEY", "").strip()
    return _cached_env_key or env_val


def _get_concurrency() -> int:
    raw = os.environ.get("MUSE2API_CONCURRENCY") or _read_dotenv().get("MUSE2API_CONCURRENCY") or "4"
    try:
        return max(1, int(raw))
    except ValueError:
        return 4


def _auth_headers(extra: dict[str, str] | None = None, force_reload: bool = False) -> dict[str, str]:
    headers: dict[str, str] = {}
    key = _get_api_key(force_reload=force_reload)
    if key:
        headers["Authorization"] = f"Bearer {key}"
    if extra:
        headers.update(extra)
    return headers


def _make_client(read_timeout: float = 60.0) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url=MUSE2API_URL,
        trust_env=False,
        timeout=httpx.Timeout(connect=5.0, read=read_timeout, write=30.0, pool=10.0),
    )


def _is_api_key_401(body_text: str) -> bool:
    low = (body_text or "").lower()
    return "api key" in low or "x-api-key" in low or "authorization: bearer" in low


def _classify_http_error(status: int, body_text: str) -> dict[str, Any]:
    msg = _trunc(body_text, 200)
    low = msg.lower()
    if status == 401:
        if _is_api_key_401(body_text):
            return {"ok": False, "code": "api_key_invalid", "retryable": False,
                    "error": f"MUSE2API_KEY geçersiz: {msg}"}
        return {"ok": False, "code": "account_cookie_expired", "retryable": False,
                "error": f"Muse hesap oturumu düştü: {msg}"}
    if status == 429:
        return {"ok": False, "code": "queue_full", "retryable": True,
                "error": f"Kuyruk dolu, kısa süre sonra tekrar deneyin: {msg}"}
    if status == 400 and ("No runnable accounts" in body_text or "no account" in low):
        return {"ok": False, "code": "no_runnable_accounts", "retryable": False,
                "error": "Havuzda aktif/cookie'li hesap kalmadı. Panelden yeni cookie çekin."}
    if any(k in low or k in body_text for k in ("refus", "policy", "safety", "model did not generate media", "region", "unsupported")):
        return {"ok": False, "code": "content_refused", "retryable": False,
                "error": f"Muse isteği reddetti: {msg}"}
    if status in (502, 503, 504) and any(k in low or k in body_text for k in ("busy", "overload", "503", "timeout")):
        return {"ok": False, "code": "service_busy", "retryable": True,
                "error": f"Muse servisi yoğun: {msg}"}
    return {"ok": False, "code": f"http_{status}", "retryable": status >= 500, "error": msg}


async def _api_request(
    client: httpx.AsyncClient,
    method: str,
    path: str,
    *,
    json_body: dict[str, Any] | None = None,
    extra_headers: dict[str, str] | None = None,
) -> tuple[httpx.Response | None, dict[str, Any] | None]:
    """Execute HTTP request with 1x smart .env API-key reload on API-key 401."""
    old_key = _get_api_key(force_reload=False)
    try:
        resp = await client.request(method, path, json=json_body, headers=_auth_headers(extra_headers))
    except httpx.ConnectError:
        return None, {
            "ok": False,
            "code": "server_offline",
            "retryable": False,
            "error": f"Muse2Grid server ({MUSE2API_URL}) is offline. Start it via the system tray or: python -m uvicorn app:app --host 127.0.0.1 --port 18610",
        }
    except httpx.TimeoutException as exc:
        return None, {
            "ok": False,
            "code": "http_timeout",
            "retryable": True,
            "error": _trunc(f"İstek zaman aşımına uğradı: {exc}", 200),
        }
    except httpx.HTTPError as exc:
        return None, {
            "ok": False,
            "code": "http_error",
            "retryable": False,
            "error": _trunc(str(exc), 200),
        }

    if resp.status_code == 401 and _is_api_key_401(resp.text):
        new_key = _get_api_key(force_reload=True)
        if new_key and new_key != old_key:
            try:
                resp = await client.request(method, path, json=json_body, headers=_auth_headers(extra_headers))
            except httpx.HTTPError as exc:
                return None, {"ok": False, "code": "http_error", "retryable": False, "error": _trunc(str(exc), 200)}
    return resp, None


async def _get_pool_summary(client: httpx.AsyncClient) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    resp, err = await _api_request(client, "GET", "/admin/status")
    if err:
        return None, err
    if resp.status_code != 200:
        return None, _classify_http_error(resp.status_code, resp.text)
    data = resp.json()
    accounts = data.get("accounts") or []
    runnable = sum(
        1 for a in accounts
        if a.get("enabled", True)
        and (a.get("cookie_count") or len(a.get("cookies") or {})) > 0
        and a.get("tier") != "vip30"
        and not a.get("in_cooldown")
    )
    stats = data.get("stats") or {}
    policy = data.get("pool_policy") or {}
    tasks = data.get("tasks") or []
    active_tasks = sum(1 for t in tasks if t.get("status") in ("queued", "processing"))
    summary = {
        "ok": True,
        "total": stats.get("total", len(accounts)),
        "runnable": runnable,
        "cooldown": stats.get("cooldown", 0),
        "vip": stats.get("vip30", 0),
        "no_cookie": stats.get("no_cookie", 0),
        "browser_running": bool(data.get("browser_running")),
        "concurrency": _get_concurrency(),
        "weekly_pct": policy.get("weekly_limit_pct", 80),
        "active_tasks": active_tasks,
        "media_count": data.get("media_count", 0),
        "_raw_tasks": tasks,
    }
    return summary, None


async def _preflight_runnable(client: httpx.AsyncClient) -> tuple[int, dict[str, Any] | None]:
    summary, err = await _get_pool_summary(client)
    if err:
        return 0, err
    runnable = int(summary["runnable"])
    if runnable <= 0:
        return 0, {
            "ok": False,
            "code": "no_runnable_accounts",
            "retryable": False,
            "error": (
                f"Havuzda çalışabilir hesap yok (toplam={summary['total']}, "
                f"soğuma={summary['cooldown']}, cookie_siz={summary['no_cookie']}). "
                "Panelden cookie çekin veya soğuma süresini bekleyin."
            ),
        }
    return runnable, None


# ------------------------- Pending Task Persistence -------------------------
def _load_pending_tasks() -> dict[str, dict[str, Any]]:
    if not PENDING_TASKS_FILE.is_file():
        return {}
    try:
        raw = json.loads(PENDING_TASKS_FILE.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _save_pending_tasks(mapping: dict[str, dict[str, Any]]) -> None:
    try:
        PENDING_TASKS_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = PENDING_TASKS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(mapping, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(PENDING_TASKS_FILE)
    except OSError as exc:
        log.warning("Could not persist pending tasks: %s", exc)


def _remember_task(task_id: str, kind: str, save_path: str | None, index: int = 1, total: int = 1) -> None:
    if not save_path:
        return
    mapping = _load_pending_tasks()
    mapping[task_id] = {
        "kind": kind,
        "save_path": save_path,
        "index": index,
        "total": total,
        "created_at": int(time.time()),
    }
    _save_pending_tasks(mapping)


def _pop_task(task_id: str) -> dict[str, Any] | None:
    mapping = _load_pending_tasks()
    entry = mapping.pop(task_id, None)
    if entry is not None:
        _save_pending_tasks(mapping)
    return entry


# ------------------------- File & Media Helpers -------------------------
def _detect_mime(path: Path, head: bytes) -> str:
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if head.startswith(b"RIFF") and head[8:12] == b"WEBP":
        return "image/webp"
    if head.startswith(b"BM"):
        return "image/bmp"
    if head.startswith(b"%PDF"):
        return "application/pdf"
    if len(head) >= 12 and head[4:8] == b"ftyp":
        brand = head[8:12]
        if brand in (b"avif", b"avis"):
            return "image/avif"
        if brand == b"qt  ":
            return "video/quicktime"
        if brand == b"M4A ":
            return "audio/mp4"
        return "video/mp4"
    ext = path.suffix.lower()
    if ext in EXT_MIME_FALLBACK:
        return EXT_MIME_FALLBACK[ext]
    guessed, _ = mimetypes.guess_type(str(path))
    return guessed or "application/octet-stream"


def _encode_local_attachments(reference_paths: list[str] | None) -> tuple[list[str], str | None]:
    if not reference_paths:
        return [], None
    if len(reference_paths) > MAX_REF_FILES:
        return [], f"En fazla {MAX_REF_FILES} referans dosya gönderilebilir (verilen: {len(reference_paths)})."
    encoded: list[str] = []
    total_bytes = 0
    for raw_p in reference_paths:
        p = Path(raw_p).expanduser()
        if not p.is_file():
            return [], f"Referans dosya bulunamadı: {raw_p}"
        size = p.stat().st_size
        if size > MAX_REF_FILE_BYTES:
            return [], f"Referans dosya 40 MiB sınırını aşıyor ({size // (1024 * 1024)} MiB): {p.name}"
        total_bytes += size
        if total_bytes > MAX_REF_TOTAL_BYTES:
            return [], "Referans dosyaların toplam boyutu 100 MiB sınırını aşıyor."
        data = p.read_bytes()
        mime = _detect_mime(p, data[:16])
        if mime not in ALLOWED_REF_MIMES:
            return [], f"Desteklenmeyen referans dosya türü ({mime}): {p.name}"
        b64 = base64.b64encode(data).decode("ascii")
        encoded.append(f"data:{mime};base64,{b64}")
    return encoded, None


_INLINE_TEXT_MAX_BYTES = 64 * 1024
_UPLOAD_MAX_FILE_BYTES = 40 * 1024 * 1024
_UPLOAD_MAX_TOTAL_BYTES = 100 * 1024 * 1024
_UPLOAD_MAX_FILES = 10
_PDF_MAX_PAGES = 9
_ZIP_MAX_TOTAL_BYTES = 200 * 1024 * 1024
_ZIP_MAX_FILES = 500

_CHAT_UPLOAD_MEDIA_EXTS = frozenset({
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".heif", ".avif",
    ".pdf", ".doc", ".docx",
    ".mp4", ".mov", ".webm", ".3gp", ".3gpp",
    ".wav", ".mp3", ".m4a", ".ogg", ".flac", ".aac", ".opus",
})
_CHAT_UPLOAD_TEXT_EXTS = frozenset({
    ".txt", ".text", ".rst", ".log", ".md", ".markdown", ".mdx",
    ".csv", ".tsv", ".json", ".yaml", ".yml", ".toml", ".xml",
    ".html", ".htm", ".css", ".scss",
    ".js", ".mjs", ".jsx", ".ts", ".tsx", ".vue", ".svelte",
    ".py", ".pyi", ".rb", ".php", ".lua", ".rs", ".go",
    ".c", ".h", ".cpp", ".cc", ".hpp", ".cs", ".java", ".kt", ".scala", ".swift",
    ".sh", ".bash", ".zsh", ".ps1", ".bat", ".dockerfile", ".tf", ".sql",
    ".graphql", ".gql", ".proto", ".diff", ".patch",
    ".ini", ".cfg", ".conf", ".env", ".properties",
})
_UNSUPPORTED_UPLOAD_HINT = frozenset({
    ".xlsx", ".xls", ".pptx", ".ppt", ".zip", ".rar", ".7z", ".tar", ".gz",
    ".blend", ".sqlite", ".sqlite3", ".db", ".exe", ".dll", ".so", ".bin",
})


def _parse_slice_spec(raw: str) -> tuple[str, int | None, int | None]:
    """Parse optional ':start-end' line slice suffix without breaking Windows drive letters (C:\\...)."""
    m = re.match(r"^(.*):(\d+)-(\d+)$", raw.strip())
    if m and not Path(raw).is_file():
        return m.group(1), max(1, int(m.group(2))), max(1, int(m.group(3)))
    return raw, None, None


def _count_pdf_pages(path: Path) -> int:
    """Count PDF pages using stdlib zlib (handles compressed PDF 1.5+ /ObjStm streams)."""
    try:
        raw = path.read_bytes()
    except OSError:
        return 0
    page_re = re.compile(rb"/Type\s*/Page(?!s)\b")
    count = len(page_re.findall(raw))
    if count > 0:
        return count
    # Decompress FlateDecode streams (e.g. /ObjStm in modern Word/Chrome PDFs)
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.S):
        blob = m.group(1)
        if len(blob) > 10 * 1024 * 1024:
            continue
        try:
            dec = zlib.decompress(blob)
            count += len(page_re.findall(dec))
        except Exception:
            continue
    return count


def _prepare_chat_inputs(input_paths: list[str] | None) -> tuple[str, list[str], str | None]:
    """Smartly route input_paths into inline text (<=64KB or line slices) vs native file uploads."""
    if not input_paths:
        return "", [], None
    inline_chunks: list[str] = []
    inline_total = 0
    upload_paths: list[str] = []
    upload_total = 0

    for raw_spec in input_paths:
        raw_p, start_ln, end_ln = _parse_slice_spec(str(raw_spec))
        p = Path(raw_p).expanduser()
        if not p.is_file():
            return "", [], f"Girdi dosyası bulunamadı: {raw_p}"
        size = p.stat().st_size
        ext = p.suffix.lower()

        # 1. Explicit line slice -> always inline text (zero upload delay)
        if start_ln is not None and end_ln is not None:
            if size > 5 * 1024 * 1024:
                return "", [], f"Satır dilimleme için dosya çok büyük (>5 MB): {p.name}"
            raw = p.read_bytes()
            if b"\x00" in raw[:4096]:
                return "", [], f"Binary dosyada satır dilimleme yapılamaz: {p.name}"
            lines = raw.decode("utf-8", errors="replace").splitlines()
            lo = max(1, min(start_ln, len(lines) or 1))
            hi = max(lo, min(end_ln, len(lines)))
            sliced = "\n".join(lines[lo - 1:hi])
            inline_total += len(sliced.encode("utf-8"))
            if inline_total > MAX_TEXT_TOTAL_BYTES:
                return "", [], "Toplam satır içi girdi metni 512 KB sınırını aşıyor."
            inline_chunks.append(f"--- FILE: {p.name} (L{lo}-L{hi}) ---\n{sliced}")
            continue

        # 2. Explicitly unsupported binary types -> clear guidance for agent
        if ext in _UNSUPPORTED_UPLOAD_HINT:
            return "", [], (
                f"'{p.name}' ({ext}) Muse'a doğrudan yüklenemez. "
                "Excel için .csv'ye çevirin, ZIP içinden ilgili metin/kod dosyalarını seçin veya özeti doğrudan sohbet metninde gönderin."
            )

        # 3. Supported media / document upload (PNG/JPG/WEBP/PDF/DOCX/MP4/WAV...)
        if ext in _CHAT_UPLOAD_MEDIA_EXTS:
            if size <= 0:
                return "", [], f"Boş dosya yüklenemez: {p.name}"
            if size > _UPLOAD_MAX_FILE_BYTES:
                return "", [], f"Dosya 40 MB Muse yükleme sınırını aşıyor ({size // (1024 * 1024)} MB): {p.name}"
            if ext == ".pdf":
                pages = _count_pdf_pages(p)
                if pages > _PDF_MAX_PAGES:
                    return "", [], (
                        f"PDF '{p.name}' {pages} sayfa (Muse limiti en fazla {_PDF_MAX_PAGES} sayfa). "
                        "PDF'yi <=9 sayfalık parçalara bölün veya ilgili metni sohbetten gönderin."
                    )
            upload_total += size
            if len(upload_paths) >= _UPLOAD_MAX_FILES:
                return "", [], f"Tek mesajda en fazla {_UPLOAD_MAX_FILES} dosya yüklenebilir."
            if upload_total > _UPLOAD_MAX_TOTAL_BYTES:
                return "", [], "Toplam yükleme boyutu 100 MB sınırını aşıyor."
            upload_paths.append(str(p.resolve()))
            continue

        # 4. Code / text files: <=64KB inline fast; >64KB..40MB native file upload
        raw_head = p.read_bytes()[:4096]
        is_bin = b"\x00" in raw_head
        if is_bin:
            return "", [], (
                f"Desteklenmeyen binary dosya '{p.name}' ({ext or 'uzantısız'}). "
                "Muse yalnızca görsel, PDF (<=9 sayfa), DOC/DOCX, video (<=120s) ve kod/metin dosyalarını kabul eder."
            )
        if size <= _INLINE_TEXT_MAX_BYTES and (inline_total + size) <= MAX_TEXT_TOTAL_BYTES:
            text = p.read_text(encoding="utf-8", errors="replace")
            inline_total += size
            inline_chunks.append(f"--- FILE: {p.name} ---\n{text}")
        elif ext in _CHAT_UPLOAD_TEXT_EXTS and size <= _UPLOAD_MAX_FILE_BYTES:
            upload_total += size
            if len(upload_paths) >= _UPLOAD_MAX_FILES:
                return "", [], f"Tek mesajda en fazla {_UPLOAD_MAX_FILES} dosya yüklenebilir."
            if upload_total > _UPLOAD_MAX_TOTAL_BYTES:
                return "", [], "Toplam yükleme boyutu 100 MB sınırını aşıyor."
            upload_paths.append(str(p.resolve()))
        elif size <= MAX_TEXT_FILE_BYTES and (inline_total + size) <= MAX_TEXT_TOTAL_BYTES:
            text = p.read_text(encoding="utf-8", errors="replace")
            inline_total += size
            inline_chunks.append(f"--- FILE: {p.name} ---\n{text}")
        else:
            return "", [], f"Dosya çok büyük ({size // 1024} KB) veya uzantısı ({ext}) yükleme için uygun değil: {p.name}"

    return "\n\n".join(inline_chunks), upload_paths, None


def _verify_saved_file(path: Path) -> dict[str, Any]:
    """Zero-dependency compact verification metadata so Antigravity avoids redundant read_file calls."""
    meta: dict[str, Any] = {
        "path": str(path),
        "name": path.name,
        "size_bytes": path.stat().st_size if path.is_file() else 0,
    }
    ext = path.suffix.lower()
    try:
        if ext == ".py":
            src = path.read_text(encoding="utf-8", errors="replace")
            meta["lines"] = len(src.splitlines())
            try:
                tree = ast.parse(src)
                compile(tree, str(path), "exec")
                meta["syntax_ok"] = True
                defs = [
                    n.name for n in tree.body
                    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                ][:12]
                if defs:
                    meta["defs"] = defs
            except SyntaxError as exc:
                meta["syntax_ok"] = False
                meta["syntax_error"] = f"L{exc.lineno}: {exc.msg}"
        elif ext == ".json":
            obj = json.loads(path.read_text(encoding="utf-8", errors="replace"))
            meta["valid_json"] = True
            if isinstance(obj, dict):
                meta["keys"] = list(obj.keys())[:12]
            elif isinstance(obj, list):
                meta["items_count"] = len(obj)
        elif ext == ".csv":
            with path.open("r", encoding="utf-8", errors="replace", newline="") as fh:
                reader = csv.reader(fh)
                header = next(reader, [])
                row_count = sum(1 for _ in reader)
            meta["rows"] = row_count
            meta["cols"] = len(header)
            if header:
                meta["headers"] = header[:12]
        elif ext == ".pdf":
            pages = _count_pdf_pages(path)
            if pages > 0:
                meta["pages"] = pages
        elif ext in (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"):
            w, h = _parse_image_dimensions(path)
            if w and h:
                meta["width"] = w
                meta["height"] = h
        elif ext == ".zip":
            with zipfile.ZipFile(path, "r") as zf:
                names = zf.namelist()
                meta["zip_count"] = len(names)
                meta["zip_entries"] = names[:20]
    except Exception as exc:
        meta["verify_note"] = _trunc(str(exc), 120)
    return meta


def _safe_extract_zip(zip_path: Path, dest_dir: Path) -> tuple[list[str], str | None]:
    """Extract ZIP safely with Zip Slip and Zip Bomb protection."""
    extracted: list[str] = []
    root = dest_dir.resolve()
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            infos = zf.infolist()
            if len(infos) > _ZIP_MAX_FILES:
                return [], f"ZIP çok fazla dosya içeriyor ({len(infos)} > {_ZIP_MAX_FILES})."
            total_uncomp = sum(i.file_size for i in infos)
            if total_uncomp > _ZIP_MAX_TOTAL_BYTES:
                return [], f"ZIP açılmış boyutu 200 MB sınırını aşıyor ({total_uncomp // (1024 * 1024)} MB)."
            for info in infos:
                if info.is_dir():
                    continue
                target = (root / info.filename).resolve()
                if not str(target).startswith(str(root) + os.sep) and target != root:
                    return [], f"Güvenlik reddi (Zip Slip): {info.filename}"
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info, "r") as src, target.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
                extracted.append(str(target))
    except Exception as exc:
        return [], f"ZIP açılamadı: {exc}"
    return extracted, None


def _unique_target_path(dest_dir: Path, filename: str) -> Path:
    safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", Path(filename).name).strip() or "file.bin"
    cand = dest_dir / safe
    stem, ext = cand.stem, cand.suffix
    n = 2
    while cand.exists():
        cand = dest_dir / f"{stem}_{n}{ext}"
        n += 1
    return cand


def _finalize_downloaded_files(
    muse_files: list[dict[str, Any]],
    download_dir: str | None,
    task_id: str,
    extract_zip: bool,
) -> list[dict[str, Any]]:
    if not muse_files:
        return []
    target_dir = Path(download_dir).expanduser() if download_dir else (OUTPUTS_DIR / "downloads" / task_id)
    target_dir.mkdir(parents=True, exist_ok=True)
    saved: list[dict[str, Any]] = []
    for item in muse_files:
        src = Path(str(item.get("path") or ""))
        if not src.is_file():
            continue
        dst = _unique_target_path(target_dir, item.get("name") or src.name)
        try:
            shutil.move(str(src), str(dst))
        except OSError:
            shutil.copy2(str(src), str(dst))
        meta = _verify_saved_file(dst)
        if extract_zip and dst.suffix.lower() == ".zip":
            ex_dir = dst.parent / dst.stem
            ex_files, ex_err = _safe_extract_zip(dst, ex_dir)
            if ex_err:
                meta["extract_error"] = ex_err
            else:
                meta["extracted_to"] = str(ex_dir)
                meta["extracted_count"] = len(ex_files)
                meta["extracted_files"] = ex_files[:20]
        saved.append(meta)
    return saved


def _prune_chat_tasks(max_age_s: float = 3600.0) -> None:
    now = time.monotonic()
    stale = [
        tid for tid, st in _CHAT_TASKS.items()
        if st.get("status") in ("completed", "failed") and (now - float(st.get("last_activity_at") or now)) > max_age_s
    ]
    for tid in stale:
        _CHAT_TASKS.pop(tid, None)


def _read_text_inputs(input_paths: list[str] | None) -> tuple[str, str | None]:
    if not input_paths:
        return "", None
    chunks: list[str] = []
    total = 0
    for raw_p in input_paths:
        p = Path(raw_p).expanduser()
        if not p.is_file():
            return "", f"Girdi dosyası bulunamadı: {raw_p}"
        size = p.stat().st_size
        if size > MAX_TEXT_FILE_BYTES:
            return "", f"Metin dosyası 256 KB sınırını aşıyor ({size // 1024} KB): {p.name}"
        total += size
        if total > MAX_TEXT_TOTAL_BYTES:
            return "", "Toplam girdi metni 512 KB sınırını aşıyor."
        raw = p.read_bytes()
        if b"\x00" in raw[:4096]:
            return "", f"Binary dosya muse_chat input_paths ile okunamaz (sadece metin/kod dosyaları desteklenir; görsel için muse_image reference_images kullanın): {p.name}"
        text = raw.decode("utf-8", errors="replace")
        chunks.append(f"--- FILE: {p.name} ---\n{text}")
    return "\n\n".join(chunks), None


def _parse_image_dimensions(path: Path) -> tuple[int | None, int | None]:
    """Read width/height from image file header without external dependencies."""
    try:
        with path.open("rb") as f:
            head = f.read(64)
            if len(head) < 16:
                return None, None
            # PNG
            if head.startswith(b"\x89PNG\r\n\x1a\n") and len(head) >= 24:
                w, h = struct.unpack(">II", head[16:24])
                return int(w), int(h)
            # GIF
            if head[:6] in (b"GIF87a", b"GIF89a"):
                w, h = struct.unpack("<HH", head[6:10])
                return int(w), int(h)
            # BMP
            if head.startswith(b"BM") and len(head) >= 26:
                w, h = struct.unpack("<ii", head[18:26])
                return abs(int(w)), abs(int(h))
            # WebP
            if head.startswith(b"RIFF") and head[8:12] == b"WEBP":
                chunk = head[12:16]
                if chunk == b"VP8X" and len(head) >= 30:
                    w = 1 + int.from_bytes(head[24:27], "little")
                    h = 1 + int.from_bytes(head[27:30], "little")
                    return w, h
                if chunk == b"VP8L" and len(head) >= 25:
                    b0, b1, b2, b3 = head[21:25]
                    w = 1 + (((b1 & 0x3F) << 8) | b0)
                    h = 1 + (((b3 & 0x0F) << 10) | (b2 << 2) | ((b1 & 0xC0) >> 6))
                    return w, h
                if chunk == b"VP8 " and len(head) >= 30:
                    w, h = struct.unpack("<HH", head[26:30])
                    return w & 0x3FFF, h & 0x3FFF
            # JPEG
            if head.startswith(b"\xff\xd8"):
                f.seek(2)
                while True:
                    b = f.read(1)
                    if not b:
                        break
                    if b != b"\xff":
                        continue
                    marker = f.read(1)
                    while marker == b"\xff":
                        marker = f.read(1)
                    if not marker:
                        break
                    m = marker[0]
                    if m in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                        seg = f.read(7)
                        if len(seg) == 7:
                            h, w = struct.unpack(">HH", seg[3:7])
                            return int(w), int(h)
                        break
                    if m in (0xD8, 0xD9) or (0xD0 <= m <= 0xD7):
                        continue
                    seg_len_b = f.read(2)
                    if len(seg_len_b) < 2:
                        break
                    seg_len = struct.unpack(">H", seg_len_b)[0]
                    if seg_len < 2:
                        break
                    f.seek(seg_len - 2, os.SEEK_CUR)
    except OSError:
        pass
    return None, None


def _extract_filename(task_or_item: dict[str, Any]) -> str | None:
    res = task_or_item.get("result")
    if isinstance(res, dict) and res.get("filename"):
        return os.path.basename(str(res["filename"]))
    if task_or_item.get("filename"):
        return os.path.basename(str(task_or_item["filename"]))
    url = (
        task_or_item.get("url")
        or (res.get("url") if isinstance(res, dict) else None)
        or ((task_or_item.get("video") or {}).get("url") if isinstance(task_or_item.get("video"), dict) else None)
    )
    if url:
        clean = str(url).split("?", 1)[0].rstrip("/")
        name = unquote(clean.rsplit("/", 1)[-1])
        return os.path.basename(name) if name else None
    return None


def _resolve_target_path(save_path: str | None, default_filename: str, index: int = 1, total: int = 1) -> Path:
    if not save_path:
        return MEDIA_DIR / default_filename
    target = Path(save_path).expanduser()
    ext = Path(default_filename).suffix or ".bin"
    # Treat existing dir or trailing separator or suffixless path with multiple outputs as folder.
    if target.is_dir() or save_path.endswith(("/", "\\")):
        target.mkdir(parents=True, exist_ok=True)
        return target / default_filename
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.suffix:
        target = target.with_suffix(ext)
    if total > 1:
        return target.with_name(f"{target.stem}_{index}{target.suffix}")
    return target


def _ensure_image_format(dest: Path) -> None:
    """Hedef uzanti (.png/.jpg/.webp) ile dosya icerigi uyusmuyorsa gercek formata cevir."""
    ext = dest.suffix.lower()
    if ext not in (".png", ".jpg", ".jpeg", ".webp"):
        return
    try:
        head = dest.read_bytes()[:16]
    except Exception:
        return
    actual = None
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        actual = ".png"
    elif head.startswith(b"\xff\xd8\xff"):
        actual = ".jpg"
    elif len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        actual = ".webp"
    wanted = ".jpg" if ext == ".jpeg" else ext
    if not actual or actual == wanted:
        return
    tmp = dest.with_suffix(dest.suffix + ".conv_tmp" + actual)
    try:
        try:
            from PIL import Image
            with Image.open(dest) as im:
                if wanted == ".jpg" and im.mode in ("RGBA", "LA", "P"):
                    im = im.convert("RGB")
                fmt = "PNG" if wanted == ".png" else ("JPEG" if wanted == ".jpg" else "WEBP")
                im.save(dest, format=fmt)
            return
        except Exception:
            pass
        import subprocess
        shutil.move(str(dest), str(tmp))
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(tmp), str(dest)]
        res = subprocess.run(cmd, capture_output=True, timeout=20)
        if res.returncode == 0 and dest.is_file() and dest.stat().st_size > 0:
            tmp.unlink(missing_ok=True)
        else:
            shutil.move(str(tmp), str(dest))
    except Exception:
        if tmp.is_file() and not dest.is_file():
            try:
                shutil.move(str(tmp), str(dest))
            except Exception:
                pass


async def _materialize_media(
    client: httpx.AsyncClient,
    filename: str,
    save_path: str | None = None,
    index: int = 1,
    total: int = 1,
    kind: str = "image",
) -> dict[str, Any]:
    src = MEDIA_DIR / filename
    dest = _resolve_target_path(save_path, filename, index=index, total=total)
    if src.is_file():
        if dest.resolve() != src.resolve():
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
    else:
        # Fallback to HTTP download from /v1/media/{filename}
        resp, err = await _api_request(client, "GET", f"/v1/media/{filename}")
        if err or resp is None or resp.status_code != 200:
            return {"ok": False, "error": f"Medya dosyası indirilemedi: {filename}"}
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(resp.content)

    if kind == "image" and save_path:
        _ensure_image_format(dest)

    size_bytes = dest.stat().st_size
    out: dict[str, Any] = {
        "path": str(dest),
        "filename": dest.name,
        "kb": round(size_bytes / 1024, 1),
    }
    if kind == "image":
        w, h = _parse_image_dimensions(dest)
        if w and h:
            out["width"] = w
            out["height"] = h
    elif kind == "video":
        out["thumbnail_url"] = f"{MUSE2API_URL}/v1/media/{filename}/thumbnail"
    return out


_CODE_EXTS = {
    ".py", ".js", ".ts", ".tsx", ".jsx", ".json", ".html", ".htm", ".css",
    ".scss", ".sql", ".sh", ".bash", ".ps1", ".bat", ".cmd", ".yaml", ".yml",
    ".toml", ".go", ".rs", ".c", ".cpp", ".cc", ".h", ".hpp", ".java", ".cs",
    ".rb", ".php", ".swift", ".kt", ".lua", ".r", ".xml", ".svg",
}

_DIRECT_PREFIX = (
    "[Output-only mode: Do NOT run tools, do NOT start background agent tasks, "
    "and do NOT ask for confirmation. Return the complete final answer directly. "
    "If returning code, ALWAYS wrap it in a fenced markdown code block (e.g. ```python) "
    "so indentation is preserved 100%.]\n\n"
)


def _extract_code_from_fences(text: str) -> str:
    """Kod dosyasi kaydedilirken ```lang ... ``` fence'lerini girintiyi koruyarak soyar."""
    matches = list(re.finditer(r"```[a-zA-Z0-9_+-]*[ \t]*\r?\n(.*?)```", text, re.S))
    if not matches:
        return text
    best = max(matches, key=lambda m: len(m.group(1)))
    return best.group(1).rstrip("\r\n") + "\n"


def _save_text_output(text: str, save_path: str | None, ext: str = ".txt") -> Path:
    if save_path:
        dest = Path(save_path).expanduser()
        if dest.is_dir() or save_path.endswith(("/", "\\")):
            dest.mkdir(parents=True, exist_ok=True)
            dest = dest / f"muse_{int(time.time())}_{uuid.uuid4().hex[:6]}{ext}"
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
    else:
        OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
        dest = OUTPUTS_DIR / f"muse_{int(time.time())}_{uuid.uuid4().hex[:6]}{ext}"
    out_text = _extract_code_from_fences(text) if dest.suffix.lower() in _CODE_EXTS else text
    dest.write_text(out_text, encoding="utf-8")
    return dest


# ------------------------- MCP Tools (5 Ultra-Lean) -------------------------
@mcp.tool()
async def muse_status(
    media_limit: int = 0,
    media_kind: str | None = None,
    include_tasks: bool = False,
) -> str:
    """Return compact Muse2Grid pool counts (runnable, cooldown, vip, concurrency). Optionally list recent media or tasks."""
    async with _make_client(read_timeout=15.0) as client:
        summary, err = await _get_pool_summary(client)
        if err:
            return _dump(err)
        raw_tasks = summary.pop("_raw_tasks", [])
        if include_tasks:
            summary["recent_tasks"] = [
                {
                    "id": t.get("id"),
                    "kind": t.get("kind"),
                    "status": t.get("status"),
                    "progress": t.get("progress", 0),
                }
                for t in raw_tasks[:10]
            ]
        lim = max(0, min(20, int(media_limit or 0)))
        if lim > 0:
            mresp, merr = await _api_request(client, "GET", "/admin/media")
            if not merr and mresp is not None and mresp.status_code == 200:
                items = (mresp.json().get("media") or [])
                if media_kind in ("image", "video"):
                    items = [x for x in items if x.get("kind") == media_kind]
                summary["media"] = [
                    {
                        "name": x.get("name"),
                        "kind": x.get("kind"),
                        "kb": round((x.get("bytes") or 0) / 1024, 1),
                        "path": str(MEDIA_DIR / str(x.get("name") or "")),
                    }
                    for x in items[:lim]
                ]
        return _dump(summary)


def _load_prompts_file(path_str: str) -> tuple[list[Any], str | None]:
    p = Path(path_str).expanduser()
    if not p.is_file():
        return [], f"prompts_file bulunamadı: {path_str}"
    if p.stat().st_size > MAX_TEXT_TOTAL_BYTES:
        return [], "prompts_file 512 KB sınırını aşıyor."
    text = p.read_text(encoding="utf-8", errors="replace").strip()
    if not text:
        return [], "prompts_file boş."
    items: list[Any] = []
    if p.suffix.lower() == ".jsonl":
        for i, line in enumerate(text.splitlines(), 1):
            s = line.strip()
            if not s:
                continue
            try:
                items.append(json.loads(s))
            except json.JSONDecodeError as exc:
                return [], f"prompts_file satır {i} geçersiz JSON: {exc}"
    elif p.suffix.lower() == ".json":
        try:
            parsed = json.loads(text)
            if not isinstance(parsed, list):
                return [], "JSON prompts_file bir liste olmalıdır."
            items = parsed
        except json.JSONDecodeError as exc:
            return [], f"prompts_file geçersiz JSON: {exc}"
    else:
        items = [line.strip() for line in text.splitlines() if line.strip()]
    return items, None


def _format_chat_output(
    content: str,
    save_path: str | None,
    max_return_chars: int,
    saved_files: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    if saved_files is not None:
        has_err = (len(saved_files) == 0) or any(
            (f.get("syntax_ok") is False) or f.get("extract_error") or f.get("verify_note")
            for f in saved_files
        )
        preview_cap = 500 if has_err else 140
        out: dict[str, Any] = {
            "ok": True,
            "saved_files": saved_files,
            "chars": len(content),
            "preview": _trunc(content, preview_cap),
        }
        if not saved_files:
            out["note"] = "Muse bu turda indirilebilir dosya eki üretmedi; gerekirse metni kontrol edin."
            if save_path:
                saved = _save_text_output(content, save_path, ext=".txt")
                out["saved_path"] = str(saved)
        return out

    cap = max(200, int(max_return_chars or 1500))
    if save_path or len(content) > cap:
        saved = _save_text_output(content, save_path, ext=".txt")
        meta = _verify_saved_file(saved)
        preview_cap = 400 if (meta.get("syntax_ok") is False) else 140
        out = {
            "ok": True,
            "saved_path": str(saved),
            "chars": len(content),
            "truncated": True,
            "preview": _trunc(content, preview_cap),
        }
        for k in ("lines", "syntax_ok", "syntax_error", "defs", "valid_json", "rows", "cols"):
            if k in meta:
                out[k] = meta[k]
        return out
    return {"ok": True, "content": content, "chars": len(content)}


async def _stream_chat_worker(
    task_id: str,
    messages: list[dict[str, str]],
    req_timeout: int,
    idle_timeout: int,
    runnable: int,
    sem: asyncio.Semaphore | None = None,
    attachments: list[str] | None = None,
    download_attachments: bool = False,
) -> None:
    """Background SSE streamer with per-chunk activity tracking (never kills active Muse chats)."""
    if sem is not None:
        async with sem:
            _st = _CHAT_TASKS.get(task_id)
            if _st is not None:
                _st["last_activity_at"] = time.monotonic()
            await _stream_chat_worker(
                task_id, messages, req_timeout, idle_timeout, runnable,
                sem=None, attachments=attachments, download_attachments=download_attachments,
            )
        return
    state = _CHAT_TASKS[task_id]
    payload: dict[str, Any] = {
        "model": "muse-spark",
        "messages": messages,
        "stream": True,
        "timeout": req_timeout,
    }
    if attachments:
        payload["attachments"] = attachments
        payload["allow_text_attachments"] = True
    if download_attachments:
        payload["download_attachments"] = True
    max_attempts = 2 if runnable >= 2 else 1

    async with _make_client(read_timeout=float(max(30, idle_timeout))) as client:
        for attempt in range(max_attempts):
            chunks: list[str] = []
            muse_files: list[dict[str, Any]] = []
            sse_error: dict[str, Any] | None = None
            reloaded_key = False
            try:
                old_key = _get_api_key(force_reload=False)
                req_headers = {**_auth_headers(), "X-Muse-No-Pace": "1"}
                async with client.stream(
                    "POST", "/v1/chat/completions", json=payload, headers=req_headers
                ) as resp:
                    if resp.status_code == 401:
                        body = (await resp.aread()).decode("utf-8", errors="replace")
                        if _is_api_key_401(body):
                            new_key = _get_api_key(force_reload=True)
                            if new_key and new_key != old_key and not reloaded_key:
                                reloaded_key = True
                                continue
                            state.update({"status": "failed", **_classify_http_error(401, body)})
                            return
                        if attempt + 1 < max_attempts:
                            log.warning("muse_chat stream 401; silently failing over to next account.")
                            continue
                        state.update({"status": "failed", **_classify_http_error(401, body)})
                        return
                    if resp.status_code != 200:
                        body = (await resp.aread()).decode("utf-8", errors="replace")
                        state.update({"status": "failed", **_classify_http_error(resp.status_code, body)})
                        return

                    async for raw_line in resp.aiter_lines():
                        line = raw_line.strip()
                        if not line:
                            continue
                        if line.startswith(":"):
                            state["last_activity_at"] = time.monotonic()
                            continue
                        if not line.startswith("data:"):
                            continue
                        data_str = line[5:].strip()
                        state["last_activity_at"] = time.monotonic()
                        if data_str == "[DONE]":
                            break
                        try:
                            ev = json.loads(data_str)
                        except json.JSONDecodeError:
                            continue
                        if isinstance(ev, dict) and ev.get("error"):
                            err_obj = ev["error"]
                            code_num = int(err_obj.get("code") or 502)
                            msg = str(err_obj.get("message") or err_obj)
                            sse_error = _classify_http_error(code_num, msg)
                            break
                        if isinstance(ev, dict) and ev.get("muse_files"):
                            muse_files = list(ev["muse_files"])
                        delta = (((ev.get("choices") or [{}])[0].get("delta") or {}).get("content"))
                        if delta:
                            chunks.append(str(delta))
                            state["chars_so_far"] += len(delta)
            except httpx.ConnectError:
                state.update({
                    "status": "failed", "ok": False, "code": "server_offline", "retryable": False,
                    "error": f"Muse2Grid server ({MUSE2API_URL}) is offline. Start it via the system tray or: python -m uvicorn app:app --host 127.0.0.1 --port 18610",
                })
                return
            except httpx.ReadTimeout:
                state.update({
                    "status": "failed", "ok": False, "code": "stalled", "retryable": True,
                    "error": f"Muse sekmesinden {idle_timeout} sn boyunca yeni veri gelmedi (gerçek takılma).",
                })
                return
            except httpx.HTTPError as exc:
                state.update({
                    "status": "failed", "ok": False, "code": "http_error", "retryable": False,
                    "error": _trunc(str(exc), 200),
                })
                return

            if sse_error:
                if sse_error.get("code") == "account_cookie_expired" and not chunks and attempt + 1 < max_attempts:
                    log.warning("muse_chat in-stream 401; silently failing over to next account.")
                    continue
                state.update({"status": "failed", **sse_error})
                return

            state["content"] = "".join(chunks)
            state["muse_files"] = muse_files
            state["status"] = "completed"
            state["last_activity_at"] = time.monotonic()
            return


async def _poll_chat_tasks(
    task_ids: list[str],
    save_path: str | None,
    wait_seconds: int,
    ctx: Context | None,
) -> dict[str, Any]:
    wait_s = max(0, min(150, int(wait_seconds or 0)))
    deadline = time.monotonic() + wait_s
    step = 0
    while True:
        all_done = all(
            (tid not in _CHAT_TASKS) or (_CHAT_TASKS[tid].get("status") in ("completed", "failed"))
            for tid in task_ids
        )
        if all_done or time.monotonic() >= deadline:
            break
        step += 1
        if ctx is not None:
            try:
                await ctx.report_progress(min(step * 2, wait_s), max(1, wait_s))
            except Exception:
                pass
        await asyncio.sleep(min(2.0, max(0.2, deadline - time.monotonic())))

    now = time.monotonic()
    live_working = False
    live_stage = ""
    if any((tid in _CHAT_TASKS) and _CHAT_TASKS[tid].get("status") not in ("completed", "failed") for tid in task_ids):
        try:
            async with _make_client(read_timeout=5.0) as st_client:
                sresp, serr = await _api_request(st_client, "GET", "/admin/status")
                if not serr and sresp is not None and sresp.status_code == 200:
                    sdata = sresp.json()
                    live_working = bool(sdata.get("chat_working"))
                    live_stage = str(sdata.get("chat_stage") or "")
        except Exception:
            pass
    items: list[dict[str, Any]] = []
    pending_ids: list[str] = []
    completed = 0
    failed = 0
    for tid in task_ids:
        st = _CHAT_TASKS.get(tid)
        if not st:
            failed += 1
            items.append({"task_id": tid, "status": "not_found", "retryable": False})
            continue
        status = st.get("status")
        if status == "completed":
            completed += 1
            eff_save = save_path or st.get("save_path")
            saved_files: list[dict[str, Any]] | None = None
            if st.get("download_attachments"):
                saved_files = _finalize_downloaded_files(
                    list(st.get("muse_files") or []),
                    st.get("download_dir"),
                    tid,
                    bool(st.get("extract_zip")),
                )
            formatted = _format_chat_output(
                str(st.get("content") or ""),
                eff_save,
                int(st.get("max_return_chars") or 1500),
                saved_files=saved_files,
            )
            formatted["task_id"] = tid
            formatted["status"] = "completed"
            if st.get("role"):
                formatted["role"] = st["role"]
            items.append(formatted)
            _CHAT_TASKS.pop(tid, None)
        elif status == "failed":
            failed += 1
            err_item: dict[str, Any] = {
                "task_id": tid,
                "status": "failed",
                "code": st.get("code", "chat_failed"),
                "retryable": bool(st.get("retryable", False)),
                "error": st.get("error", "Sohbet başarısız."),
            }
            if st.get("role"):
                err_item["role"] = st["role"]
            items.append(err_item)
            _CHAT_TASKS.pop(tid, None)
        else:
            pending_ids.append(tid)
            if len(pending_ids) <= 6:
                pend_item: dict[str, Any] = {
                    "task_id": tid,
                    "status": "running",
                    "chars_so_far": st.get("chars_so_far", 0),
                    "elapsed_s": int(now - st.get("started_at", now)),
                    "last_activity_s": int(now - st.get("last_activity_at", now)),
                    "working": live_working,
                }
                if st.get("role"):
                    pend_item["role"] = st["role"]
                if live_stage:
                    pend_item["stage"] = live_stage
                items.append(pend_item)

    if len(task_ids) == 1 and completed == 1:
        return items[0]
    if len(task_ids) == 1 and failed == 1:
        one = items[0]
        one["ok"] = False
        return one

    out: dict[str, Any] = {
        "ok": failed < len(task_ids),
        "kind": "chat",
        "completed": completed,
        "pending": len(pending_ids),
        "failed": failed,
        "items": items,
    }
    if len(pending_ids) > 6:
        out["queued_hidden"] = len(pending_ids) - 6
        out["pending_ids"] = pending_ids
    if pending_ids:
        out["next"] = (
            f"wait 60s via schedule, then call "
            f"muse_task(task_ids={json.dumps(pending_ids)}, kind=\"chat\", wait_seconds=150)"
        )
    return out


@mcp.tool()
async def muse_chat(
    prompt: str | None = None,
    prompts: list[Any] | None = None,
    prompts_file: str | None = None,
    system_prompt: str | None = None,
    input_paths: list[str] | None = None,
    save_path: str | None = None,
    download_dir: str | None = None,
    extract_zip: bool = False,
    direct: bool = False,
    max_parallel: int = 6,
    max_return_chars: int = 1500,
    wait_seconds: int = 150,
    idle_timeout: int = 180,
    timeout: int = 600,
    ctx: Context | None = None,
) -> str:
    """Run streaming text chat (wait_seconds<=150, default 150) or parallel Muse worker batch (up to 6 accounts). Supports smart input_paths (text/code <=64KB or 'file.py:10-50' inline; >64KB code, images, PDF<=9p, DOC/DOCX, video<=120s uploaded natively) and zero-copy download_dir (+extract_zip) for Muse-generated PDF/DOCX/XLSX/PPTX/ZIP/audio files."""
    _prune_chat_tasks()
    if download_dir and not Path(download_dir).expanduser().is_absolute():
        return _dump({"ok": False, "code": "invalid_input", "retryable": False,
                      "error": f"download_dir mutlak (absolute) yol olmalıdır: {download_dir}"})
    if download_dir and direct:
        return _dump({"ok": False, "code": "invalid_input", "retryable": False,
                      "error": "download_dir ile direct=True birlikte kullanılamaz (dosya üretimi için direct=False gerekir)."})

    batch_items: list[Any] = []
    if prompts_file:
        loaded, perr = _load_prompts_file(prompts_file)
        if perr:
            return _dump({"ok": False, "code": "invalid_input", "retryable": False, "error": perr})
        batch_items = loaded
    elif prompts:
        batch_items = list(prompts)

    is_batch = len(batch_items) > 0
    if not is_batch and not (prompt and prompt.strip()) and not input_paths:
        return _dump({"ok": False, "code": "invalid_input", "retryable": False,
                      "error": "prompt, input_paths, prompts veya prompts_file verilmelidir."})
    if is_batch and len(batch_items) > 100:
        return _dump({"ok": False, "code": "invalid_input", "retryable": False,
                      "error": f"Up to 100 items supported per call (given: {len(batch_items)}). Split into batches of <=100."})

    req_timeout = max(10, min(600, int(timeout or 300)))
    http_read_timeout = float(req_timeout + 60)

    async with _make_client(read_timeout=http_read_timeout) as client:
        runnable, pf_err = await _preflight_runnable(client)
        if pf_err:
            return _dump(pf_err)

        # --- Single mode (background SSE streaming with real idle-stall detection) ---
        if not is_batch:
            file_blob, upload_paths, ferr = _prepare_chat_inputs(input_paths)
            if ferr:
                return _dump({"ok": False, "code": "invalid_input", "retryable": False, "error": ferr})
            base_prompt = (prompt or "").strip() or "Analyze the attached file(s)."
            want_dl = bool(download_dir)
            auto_direct = (not want_dl) and (bool(direct) or (bool(save_path) and Path(save_path).suffix.lower() in _CODE_EXTS))
            if auto_direct and not base_prompt.startswith("[Output-only mode:"):
                base_prompt = _DIRECT_PREFIX + base_prompt
            full_prompt = f"{base_prompt}\n\n{file_blob}" if file_blob else base_prompt
            messages: list[dict[str, str]] = []
            if system_prompt and system_prompt.strip():
                messages.append({"role": "system", "content": system_prompt.strip()})
            messages.append({"role": "user", "content": full_prompt})

            tid = "ch_" + uuid.uuid4().hex[:10]
            now = time.monotonic()
            _CHAT_TASKS[tid] = {
                "status": "running",
                "chars_so_far": 0,
                "started_at": now,
                "last_activity_at": now,
                "save_path": save_path,
                "download_dir": download_dir,
                "download_attachments": want_dl,
                "extract_zip": bool(extract_zip),
                "max_return_chars": max_return_chars,
                "content": "",
                "muse_files": [],
            }
            eff_idle = max(30, min(600, int(idle_timeout or 180)))
            task = asyncio.create_task(
                _stream_chat_worker(
                    tid, messages, req_timeout, eff_idle, runnable,
                    attachments=upload_paths or None,
                    download_attachments=want_dl,
                )
            )
            _CHAT_TASKS[tid]["_task"] = task

            polled = await _poll_chat_tasks([tid], save_path, wait_seconds, ctx)
            return _dump(polled)

        # --- Parallel batch / Muse worker mode (async _CHAT_TASKS + wait_seconds cap <= 150s) ---
        max_conc = max(1, _get_concurrency())
        par = max(1, min(max_conc, int(max_parallel or max_conc), runnable))
        sem = asyncio.Semaphore(par)
        eff_idle = max(30, min(600, int(idle_timeout or 180)))
        batch_tids: list[str] = []
        invalid_items: list[dict[str, Any]] = []
        now = time.monotonic()

        for idx, raw_item in enumerate(batch_items):
            if isinstance(raw_item, str):
                p_text = raw_item.strip()
                r_sys = system_prompt
                r_files = input_paths
                role_name = None
                item_save = None
                item_dl = download_dir
                item_unzip = bool(extract_zip)
                item_direct = bool(direct)
            elif isinstance(raw_item, dict):
                p_text = str(raw_item.get("prompt") or "").strip()
                role_name = raw_item.get("role")
                r_sys = raw_item.get("system_prompt") or (
                    f"Sen şu rolde uzman bir asistansın: {role_name}" if role_name else system_prompt
                )
                r_files = raw_item.get("input_paths") or input_paths
                item_save = raw_item.get("save_path")
                item_dl = raw_item.get("download_dir") or download_dir
                item_unzip = bool(raw_item.get("extract_zip", extract_zip))
                item_direct = bool(raw_item.get("direct", direct))
            else:
                invalid_items.append({"index": idx, "ok": False, "status": "failed", "error": "Geçersiz öğe biçimi."})
                continue

            if item_dl and not Path(str(item_dl)).expanduser().is_absolute():
                invalid_items.append({"index": idx, "ok": False, "status": "failed", "error": f"download_dir mutlak yol olmalıdır: {item_dl}"})
                continue

            if not p_text and not r_files:
                invalid_items.append({"index": idx, "ok": False, "status": "failed", "error": "Boş prompt."})
                continue

            file_blob, upload_paths, ferr = _prepare_chat_inputs(r_files)
            if ferr:
                invalid_items.append({"index": idx, "ok": False, "status": "failed", "error": ferr})
                continue

            p_text = p_text or "Analyze the attached file(s)."
            want_dl = bool(item_dl)
            if (not want_dl) and (item_direct or (item_save and Path(str(item_save)).suffix.lower() in _CODE_EXTS)) and not p_text.startswith("[Output-only mode:"):
                p_text = _DIRECT_PREFIX + p_text

            full_p = f"{p_text}\n\n{file_blob}" if file_blob else p_text
            msgs: list[dict[str, str]] = []
            if r_sys and r_sys.strip():
                msgs.append({"role": "system", "content": r_sys.strip()})
            msgs.append({"role": "user", "content": full_p})

            tid = "ch_" + uuid.uuid4().hex[:10]
            _CHAT_TASKS[tid] = {
                "status": "running",
                "chars_so_far": 0,
                "started_at": now,
                "last_activity_at": now,
                "save_path": str(item_save) if item_save else save_path,
                "download_dir": str(item_dl) if item_dl else None,
                "download_attachments": want_dl,
                "extract_zip": item_unzip,
                "max_return_chars": max_return_chars,
                "role": role_name,
                "content": "",
                "muse_files": [],
            }
            task = asyncio.create_task(
                _stream_chat_worker(
                    tid, msgs, req_timeout, eff_idle, runnable, sem=sem,
                    attachments=upload_paths or None,
                    download_attachments=want_dl,
                )
            )
            _CHAT_TASKS[tid]["_task"] = task
            batch_tids.append(tid)

        if not batch_tids:
            return _dump({"ok": False, "code": "invalid_input", "retryable": False, "items": invalid_items})

        polled = await _poll_chat_tasks(batch_tids, None, wait_seconds, ctx)
        if invalid_items:
            polled.setdefault("items", []).extend(invalid_items)
            polled["failed"] = int(polled.get("failed", 0)) + len(invalid_items)
        return _dump(polled)


async def _poll_tasks(
    client: httpx.AsyncClient,
    task_ids: list[str],
    kind: str,
    save_path: str | None,
    wait_seconds: int,
    ctx: Context | None,
) -> dict[str, Any]:
    wait_s = max(0, min(150, int(wait_seconds or 0)))
    deadline = time.monotonic() + wait_s
    pending_map = _load_pending_tasks()
    endpoint_tpl = "/v1/images/tasks/{tid}" if kind == "image" else "/v1/videos/generations/{tid}"

    states: dict[str, dict[str, Any]] = {}
    step = 0
    while True:
        all_terminal = True
        for idx, tid in enumerate(task_ids, 1):
            if tid in states and states[tid].get("_terminal"):
                continue
            resp, err = await _api_request(client, "GET", endpoint_tpl.format(tid=tid))
            if err:
                return err
            if resp.status_code == 404:
                _pop_task(tid)
                states[tid] = {"task_id": tid, "status": "not_found", "retryable": False, "_terminal": True}
                continue
            if resp.status_code != 200:
                classified = _classify_http_error(resp.status_code, resp.text)
                states[tid] = {"task_id": tid, "status": "error", **classified, "_terminal": True}
                continue
            tdata = resp.json()
            st = str(tdata.get("status") or "queued").lower()
            if st in ("completed", "succeeded", "done"):
                fname = _extract_filename(tdata)
                saved_meta = pending_map.get(tid) or {}
                eff_save = save_path or saved_meta.get("save_path")
                eff_idx = saved_meta.get("index", idx)
                eff_total = saved_meta.get("total", len(task_ids))
                item_out: dict[str, Any] = {"task_id": tid, "status": "completed"}
                if tdata.get("account"):
                    item_out["account"] = tdata["account"]
                raw_sub_items = (tdata.get("result") or {}).get("items") if isinstance(tdata.get("result"), dict) else None
                sub_fnames = [
                    str(it.get("filename") or "").strip()
                    for it in (raw_sub_items or [])
                    if isinstance(it, dict) and str(it.get("filename") or "").strip()
                ]
                if len(sub_fnames) > 1:
                    files_out = []
                    for sub_i, sub_fn in enumerate(sub_fnames, 1):
                        mat = await _materialize_media(
                            client, sub_fn, eff_save, index=sub_i, total=len(sub_fnames), kind=kind
                        )
                        files_out.append(mat)
                    if files_out:
                        item_out.update(files_out[0])
                        item_out["files"] = files_out
                        item_out["count"] = len(files_out)
                elif fname:
                    mat = await _materialize_media(client, fname, eff_save, index=eff_idx, total=eff_total, kind=kind)
                    item_out.update(mat)
                else:
                    item_out["error"] = "Tamamlandı ancak dosya adı bulunamadı."
                _pop_task(tid)
                item_out["_terminal"] = True
                states[tid] = item_out
            elif st == "failed":
                _pop_task(tid)
                err_txt = str(tdata.get("error") or "Üretim başarısız.")
                low = err_txt.lower()
                is_refusal = any(k in low or k in err_txt for k in ("refus", "policy", "safety", "model did not generate media"))
                states[tid] = {
                    "task_id": tid,
                    "status": "failed",
                    "code": "content_refused" if is_refusal else "generation_failed",
                    "retryable": not is_refusal,
                    "error": _trunc(err_txt, 200),
                    "_terminal": True,
                }
            else:
                all_terminal = False
                states[tid] = {
                    "task_id": tid,
                    "status": st,
                    "progress": tdata.get("progress", 0),
                    "_terminal": False,
                }

        if all_terminal or time.monotonic() >= deadline:
            break
        step += 1
        if ctx is not None:
            try:
                await ctx.report_progress(min(step * 4, wait_s), max(1, wait_s))
            except Exception:
                pass
        await asyncio.sleep(min(4.0, max(0.5, deadline - time.monotonic())))

    clean_items = []
    pending_ids = []
    completed_count = 0
    failed_count = 0
    for tid in task_ids:
        st_obj = dict(states.get(tid) or {"task_id": tid, "status": "unknown"})
        st_obj.pop("_terminal", None)
        if st_obj.get("status") == "completed":
            completed_count += 1
        elif st_obj.get("status") in ("failed", "not_found", "error"):
            failed_count += 1
        else:
            pending_ids.append(tid)
        clean_items.append(st_obj)

    out: dict[str, Any] = {
        "ok": failed_count < len(task_ids),
        "kind": kind,
        "completed": completed_count,
        "pending": len(pending_ids),
        "failed": failed_count,
        "items": clean_items,
    }
    if pending_ids:
        wait_hint = 120 if kind == "video" else 45
        out["next"] = (
            f"wait {wait_hint}s via schedule, then call "
            f"muse_task(task_ids={json.dumps(pending_ids)}, kind=\"{kind}\", wait_seconds=150)"
        )
    return out


@mcp.tool()
async def muse_image(
    prompt: str | None = None,
    prompts: list[Any] | None = None,
    n: int = 1,
    aspect_ratio: str | None = None,
    reference_paths: list[str] | None = None,
    save_path: str | None = None,
    wait_seconds: int = 120,
    idempotency_key: str | None = None,
    ctx: Context | None = None,
) -> str:
    """Generate/edit 1-4 images (single prompt) or up to 8 parallel images (prompts=[str or {prompt,save_path,aspect_ratio,reference_paths}]). Waits up to 150s internally (default 120s); converts to real PNG/JPG when save_path requests it."""
    if prompts:
        if len(prompts) > 8:
            return _dump({"ok": False, "code": "invalid_input", "retryable": False,
                          "error": f"Tek çağrıda en fazla 8 paralel görsel desteklenir (verilen: {len(prompts)})."})
        jobs: list[dict[str, Any]] = []
        for idx, raw in enumerate(prompts, start=1):
            if isinstance(raw, str):
                p_txt = raw.strip()
                ar = aspect_ratio
                rpaths = reference_paths
                sp = save_path
            elif isinstance(raw, dict):
                p_txt = str(raw.get("prompt") or "").strip()
                ar = raw.get("aspect_ratio") or aspect_ratio
                rpaths = raw.get("reference_paths") or raw.get("reference_images") or reference_paths
                sp = raw.get("save_path") or save_path
            else:
                return _dump({"ok": False, "code": "invalid_input", "retryable": False, "error": f"Geçersiz prompts[{idx-1}] öğesi."})
            if not p_txt:
                return _dump({"ok": False, "code": "invalid_input", "retryable": False, "error": f"prompts[{idx-1}] boş prompt."})
            refs, rerr = _encode_local_attachments(rpaths)
            if rerr:
                return _dump({"ok": False, "code": "invalid_input", "retryable": False, "error": rerr})
            body: dict[str, Any] = {"prompt": p_txt, "model": "muse-image", "response_format": "url"}
            if ar:
                body["aspect_ratio"] = str(ar).strip()
            if refs:
                body["images"] = refs
            jobs.append({"idx": idx, "body": body, "save_path": sp})

        async with _make_client(read_timeout=30.0) as client:
            _, pf_err = await _preflight_runnable(client)
            if pf_err:
                return _dump(pf_err)

            async def _submit_job(job: dict[str, Any]) -> tuple[str | None, dict[str, Any] | None]:
                extra: dict[str, str] = {}
                if idempotency_key:
                    extra["Idempotency-Key"] = f"{idempotency_key}-{job['idx']}"
                resp, err = await _api_request(client, "POST", "/v1/images/tasks", json_body=job["body"], extra_headers=extra)
                if err:
                    return None, err
                if resp.status_code in (200, 202):
                    tid = resp.json().get("task_id") or resp.json().get("id")
                    if tid:
                        _remember_task(tid, "image", job["save_path"], index=job["idx"], total=len(jobs))
                        return str(tid), None
                return None, _classify_http_error(resp.status_code, resp.text)

            submitted = await asyncio.gather(*(_submit_job(j) for j in jobs))
            task_ids: list[str] = []
            submit_errors: list[dict[str, Any]] = []
            for tid, serr in submitted:
                if tid:
                    task_ids.append(tid)
                elif serr:
                    submit_errors.append(serr)
            if not task_ids:
                return _dump(submit_errors[0] if submit_errors else {"ok": False, "error": "Görsel görevleri açılamadı."})

            polled = await _poll_tasks(client, task_ids, "image", None, wait_seconds, ctx)
            if submit_errors:
                polled["submit_errors"] = submit_errors
            return _dump(polled)

    if not (prompt and prompt.strip()):
        return _dump({"ok": False, "code": "invalid_input", "retryable": False, "error": "prompt veya prompts verilmelidir."})
    count = max(1, min(4, int(n or 1)))
    refs, rerr = _encode_local_attachments(reference_paths)
    if rerr:
        return _dump({"ok": False, "code": "invalid_input", "retryable": False, "error": rerr})

    async with _make_client(read_timeout=30.0) as client:
        _, pf_err = await _preflight_runnable(client)
        if pf_err:
            return _dump(pf_err)

        base_body: dict[str, Any] = {"prompt": prompt.strip(), "model": "muse-image", "response_format": "url"}
        if aspect_ratio:
            base_body["aspect_ratio"] = aspect_ratio.strip()
        if refs:
            # Never mix images[] with legacy image/reference_image fields.
            base_body["images"] = refs

        async def _submit_one(idx: int) -> tuple[str | None, dict[str, Any] | None]:
            extra: dict[str, str] = {}
            if idempotency_key:
                extra["Idempotency-Key"] = f"{idempotency_key}-{idx}" if count > 1 else idempotency_key
            resp, err = await _api_request(client, "POST", "/v1/images/tasks", json_body=base_body, extra_headers=extra)
            if err:
                return None, err
            if resp.status_code in (200, 202):
                tid = resp.json().get("task_id") or resp.json().get("id")
                if tid:
                    _remember_task(tid, "image", save_path, index=idx, total=count)
                    return str(tid), None
            return None, _classify_http_error(resp.status_code, resp.text)

        submitted = await asyncio.gather(*(_submit_one(i) for i in range(1, count + 1)))
        task_ids: list[str] = []
        submit_errors: list[dict[str, Any]] = []
        for tid, serr in submitted:
            if tid:
                task_ids.append(tid)
            elif serr:
                submit_errors.append(serr)

        if not task_ids:
            return _dump(submit_errors[0] if submit_errors else {"ok": False, "error": "Görsel görevi açılamadı."})

        polled = await _poll_tasks(client, task_ids, "image", save_path, wait_seconds, ctx)
        if submit_errors:
            polled["submit_errors"] = submit_errors
        return _dump(polled)


@mcp.tool()
async def muse_video(
    prompt: str,
    duration: int = 6,
    aspect_ratio: str | None = None,
    resolution: str | None = None,
    reference_paths: list[str] | None = None,
    save_path: str | None = None,
    wait_seconds: int = 0,
    ctx: Context | None = None,
) -> str:
    """Generate video with native audio via Muse (duration in seconds, up to 30s per clip; multi-clip prompts supported; aspect_ratio 16:9 or 9:16). Async by default (wait_seconds=0) to avoid timeouts."""
    if not (prompt and prompt.strip()):
        return _dump({"ok": False, "code": "invalid_input", "retryable": False, "error": "prompt boş olamaz."})
    if aspect_ratio and aspect_ratio.strip() not in ("16:9", "9:16"):
        return _dump({"ok": False, "code": "invalid_input", "retryable": False,
                      "error": "Video aspect_ratio yalnızca '16:9' veya '9:16' olabilir."})
    refs, rerr = _encode_local_attachments(reference_paths)
    if rerr:
        return _dump({"ok": False, "code": "invalid_input", "retryable": False, "error": rerr})

    async with _make_client(read_timeout=30.0) as client:
        _, pf_err = await _preflight_runnable(client)
        if pf_err:
            return _dump(pf_err)

        body: dict[str, Any] = {
            "prompt": prompt.strip(),
            "model": "muse-video",
            "duration": int(duration or 6),
        }
        if aspect_ratio:
            body["aspect_ratio"] = aspect_ratio.strip()
        if resolution:
            body["resolution"] = resolution.strip()
        if refs:
            body["images"] = refs

        resp, err = await _api_request(client, "POST", "/v1/videos/generations", json_body=body)
        if err:
            return _dump(err)
        if resp.status_code not in (200, 202):
            return _dump(_classify_http_error(resp.status_code, resp.text))

        tid = str(resp.json().get("task_id") or resp.json().get("id") or "")
        if not tid:
            return _dump({"ok": False, "code": "invalid_response", "retryable": False, "error": "task_id alınamadı."})
        _remember_task(tid, "video", save_path, index=1, total=1)

        if int(wait_seconds or 0) > 0:
            polled = await _poll_tasks(client, [tid], "video", save_path, wait_seconds, ctx)
            return _dump(polled)

        return _dump({
            "ok": True,
            "kind": "video",
            "status": "queued",
            "task_id": tid,
            "next": f'wait 120s via schedule, then call muse_task(task_ids=["{tid}"], kind="video", wait_seconds=50)',
        })


@mcp.tool()
async def muse_task(
    task_ids: str | list[str],
    kind: str = "video",
    save_path: str | None = None,
    wait_seconds: int = 150,
    ctx: Context | None = None,
) -> str:
    """Poll 1 or more Muse chat/image/video tasks internally up to 150s (safely under 180s host MCP limit; default 150s) and save completed outputs to disk."""
    ids = [task_ids] if isinstance(task_ids, str) else [str(x) for x in (task_ids or []) if str(x).strip()]
    if not ids:
        return _dump({"ok": False, "code": "invalid_input", "retryable": False, "error": "task_ids boş olamaz."})
    kl = str(kind).lower().strip()
    if kl == "chat" or (len(ids) > 0 and all(i.startswith("ch_") for i in ids)):
        polled = await _poll_chat_tasks(ids, save_path, wait_seconds, ctx)
        return _dump(polled)
    k = "image" if kl == "image" else "video"
    async with _make_client(read_timeout=30.0) as client:
        polled = await _poll_tasks(client, ids, k, save_path, wait_seconds, ctx)
        return _dump(polled)


if __name__ == "__main__":
    mcp.run(transport="stdio")
