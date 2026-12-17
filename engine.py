"""Internal helper."""
from __future__ import annotations

import base64
import binascii
import copy
import hashlib
import http.client
import ipaddress
import mimetypes
import math
import urllib.error
import urllib.parse
import urllib.request
import json
import logging
import os
import re
import shutil
import struct
import socket
import subprocess
import tempfile
import threading
import time
import uuid
import unicodedata

from cdp import CDP, http_json
from proxy import HTTPProxyRelay, request_proxy_context

log = logging.getLogger("muse2grid")

ATT_SEL = '[data-testid^="hatch-chat-attachment-presentation-"]'
# muse.ai maxFilesPerUpload=10 / maxFileSize=40 MiB /
# maxVideoDurationSeconds=120 *_IMAGES
MAX_REFERENCE_IMAGES = 10
MAX_REFERENCE_IMAGE_BYTES = 40 * 1024 * 1024
MAX_REFERENCE_TOTAL_BYTES = 100 * 1024 * 1024
MAX_REFERENCE_VIDEO_SECONDS = 120
_MIB = 1024 * 1024

# muse ->
# // muse
# wav
REFERENCE_MIME_EXT = {
    "image/jpeg": ".jpg", "image/png": ".png", "image/gif": ".gif",
    "image/webp": ".webp", "image/heic": ".heic", "image/heif": ".heif",
    "image/avif": ".avif",
    "video/mp4": ".mp4", "video/quicktime": ".mov", "video/webm": ".webm",
    "video/3gpp": ".3gp",
    "audio/mpeg": ".mp3", "audio/wav": ".wav", "audio/mp4": ".m4a",
    "audio/ogg": ".ogg", "audio/flac": ".flac", "audio/aac": ".aac",
    "audio/opus": ".opus",
    "application/pdf": ".pdf", "application/msword": ".doc",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
}
# Muse chat upload whitelist (module 607691) also accepts code/text files up to 40 MiB.
# Kept separate from REFERENCE_MIME_EXT so image/video reference validation stays strict.
CHAT_TEXT_UPLOAD_EXTS = frozenset({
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
_MIME_ALIASES = {
    "image/jpg": "image/jpeg", "image/pjpeg": "image/jpeg",
    "video/x-m4v": "video/mp4", "video/mov": "video/quicktime",
    "audio/mp3": "audio/mpeg", "audio/x-mp3": "audio/mpeg", "audio/mpeg3": "audio/mpeg",
    "audio/x-wav": "audio/wav", "audio/wave": "audio/wav", "audio/vnd.wave": "audio/wav",
    "audio/x-m4a": "audio/mp4", "audio/m4a": "audio/mp4", "audio/x-flac": "audio/flac",
    "audio/x-aac": "audio/aac", "audio/aacp": "audio/aac",
}

_GENERIC_MIMES = {"", "application/octet-stream", "binary/octet-stream",
                  "application/binary", "application/unknown"}


def reference_kind(mime: str) -> str:
    """image / video / audio / document."""
    head = (mime or "").split("/", 1)[0]
    return head if head in ("image", "video", "audio") else "document"


def _sniff_mime(data: bytes) -> str | None:
    """Internal helper."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "audio/wav"
    if data[4:8] == b"ftyp":
        brand = data[8:12]
        if brand == b"qt  ":
            return "video/quicktime"
        if brand in (b"M4A ", b"M4B "):
            return "audio/mp4"
        if brand in (b"heic", b"heix", b"hevc", b"heim", b"heis"):
            return "image/heic"
        if brand in (b"mif1", b"msf1", b"heif"):
            return "image/heif"
        if brand in (b"avif", b"avis"):
            return "image/avif"
        if brand.startswith(b"3g"):
            return "video/3gpp"
        return "video/mp4"
    if data.startswith(b"\x1a\x45\xdf\xa3"):
        return "video/webm"
    if data.startswith(b"ID3") or data[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
        return "audio/mpeg"
    if data[:2] in (b"\xff\xf1", b"\xff\xf9"):
        return "audio/aac"
    if data.startswith(b"OggS"):
        return "audio/opus" if b"OpusHead" in data[:64] else "audio/ogg"
    if data.startswith(b"fLaC"):
        return "audio/flac"
    if data.startswith(b"%PDF"):
        return "application/pdf"
    return None


def _mp4_duration(data: bytes) -> float | None:
    """Internal helper."""
    def boxes(start: int, end: int):
        pos = start
        while pos + 8 <= end:
            size = int.from_bytes(data[pos:pos + 4], "big")
            kind = data[pos + 4:pos + 8]
            header = 8
            if size == 1 and pos + 16 <= end:
                size = int.from_bytes(data[pos + 8:pos + 16], "big")
                header = 16
            elif size == 0:
                size = end - pos
            if size < header or pos + size > end:
                return
            yield kind, pos + header, pos + size
            pos += size

    for kind, body, end in boxes(0, len(data)):
        if kind != b"moov":
            continue
        for sub, sbody, send in boxes(body, end):
            if sub != b"mvhd" or send - sbody < 20:
                continue
            if data[sbody] == 1:
                if send - sbody < 32:
                    return None
                scale = int.from_bytes(data[sbody + 20:sbody + 24], "big")
                duration = int.from_bytes(data[sbody + 24:sbody + 32], "big")
            else:
                scale = int.from_bytes(data[sbody + 12:sbody + 16], "big")
                duration = int.from_bytes(data[sbody + 16:sbody + 20], "big")
            return duration / scale if scale else None
    return None


def _webm_duration(data: bytes) -> float | None:
    """Read EBML Segment/Info duration; unknown or malformed metadata fails closed."""
    def vint(pos, end, keep_marker=False):
        if pos >= end or not data[pos]:
            raise ValueError("invalid EBML integer")
        width = 1
        while width <= 8 and not (data[pos] & (0x80 >> (width - 1))):
            width += 1
        if width > 8 or pos + width > end:
            raise ValueError("truncated EBML integer")
        value = int.from_bytes(data[pos:pos + width], "big")
        if not keep_marker:
            value &= (1 << (7 * width)) - 1
            if value == (1 << (7 * width)) - 1:
                value = None
        return value, pos + width

    def elements(start, end):
        while start < end:
            tag, pos = vint(start, end, True)
            size, body = vint(pos, end)
            stop = end if size is None else body + size
            if stop > end or stop <= start:
                raise ValueError("invalid EBML element size")
            yield tag, body, stop
            start = stop

    try:
        for tag, body, end in elements(0, len(data)):
            if tag != 0x18538067:  # Segment
                continue
            for tag, body, end in elements(body, end):
                if tag != 0x1549A966:  # Info
                    continue
                scale, duration = 1000000, None
                for tag, body, end in elements(body, end):
                    if tag == 0x2AD7B1 and 0 < end - body <= 8:
                        scale = int.from_bytes(data[body:end], "big")
                    elif tag == 0x4489 and end - body in (4, 8):
                        duration = struct.unpack(">f" if end - body == 4 else ">d", data[body:end])[0]
                return duration * scale / 1e9 if duration is not None and scale else None
    except (ValueError, struct.error):
        return None
    return None


# cookie =
# hatch_sess hatch_vml
ESSENTIAL_COOKIES = ("hatch_sess",)


class MuseAuthError(RuntimeError):
    pass


class MuseGenerationError(RuntimeError):
    pass


class MuseProxyError(MuseGenerationError):
    """The account's configured proxy failed; this is not Cookie invalidation."""


class MuseSessionUnavailable(MuseGenerationError):
    """/api/session returned 200 without an assigned workspace.

    muse.ai may rotate hatch_sess / hatch_gw in that same response and revoke the old
    values, so the merged cookies are carried here and callers must keep using them.
    """

    def __init__(self, message: str, cookies: dict | None = None,
                 cookies_exp: dict | None = None, rotated: bool = False):
        super().__init__(message)
        self.cookies = cookies or {}
        self.cookies_exp = cookies_exp or {}
        self.rotated = rotated


class MuseModelRefusalError(MuseGenerationError):
    """Muse completed the turn with text instead of the requested media."""


class MuseServiceBusyError(MuseGenerationError):
    """Muse's own media backend reported a temporary outage (overload / HTTP 503).

    Unlike a refusal this says nothing about the prompt or the account, so the
    generation is retried after a short pause while the time budget allows.
    """


class MuseQuotaExhaustedError(MuseGenerationError):
    """This account hit a weekly, media, or rate-limit cap and should rotate to another account."""


class RefImageSafetyError(MuseGenerationError):
    """A reference image source is forbidden by the configured input policy."""


class _RefImageHTTPHandler(urllib.request.HTTPHandler, urllib.request.HTTPSHandler):
    def __init__(self, address: str):
        super().__init__()
        self.address = address

    def _connection(self, host, connection_type, **kwargs):
        connection = connection_type(host, **kwargs)

        def create_connection(address, timeout, source_address):
            return socket.create_connection((self.address, address[1]), timeout, source_address)

        # Keep the original host for Host, TLS SNI and certificate validation;
        # only the socket destination is pinned to the checked address.
        connection._create_connection = create_connection
        return connection

    def http_open(self, req):
        return self.do_open(lambda host, **kw: self._connection(
            host, http.client.HTTPConnection, **kw), req)

    def https_open(self, req):
        return self.do_open(lambda host, **kw: self._connection(
            host, http.client.HTTPSConnection, **kw), req)


class _NoRefImageRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _open_public_ref_image(url: str):
    """Open one public HTTP(S) URL with DNS rebinding and redirect checks."""
    for _ in range(11):
        parsed = urllib.parse.urlsplit(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise RefImageSafetyError("Reference redirect must be a valid http(s) URL")
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        addresses = socket.getaddrinfo(parsed.hostname, port, type=socket.SOCK_STREAM)
        checked = []
        for address in addresses:
            ip = ipaddress.ip_address(address[4][0])
            if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
                ip = ip.ipv4_mapped
            if not ip.is_global:
                raise RefImageSafetyError(
                    "Reference URL denied: public addresses only; set "
                    "MUSE2API_REF_IMAGE_PRIVATE_FETCH=1")
            checked.append(str(ip))
        if not checked:
            raise urllib.error.URLError("Reference host did not resolve")
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), _NoRefImageRedirect(),
            _RefImageHTTPHandler(checked[0]))
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        try:
            return opener.open(req, timeout=20)
        except urllib.error.HTTPError as exc:
            location = exc.headers.get("Location")
            if exc.code not in (301, 302, 303, 307, 308) or not location:
                raise
            exc.close()
            url = urllib.parse.urljoin(url, location)
    raise urllib.error.URLError("Too many redirects for reference URL")


class MuseEngine:
    def __init__(self, cfg):
        self.cfg = cfg
        self.proc: subprocess.Popen | None = None
        self.browser: CDP | None = None
        self._local = threading.local()
        self._start_lock = threading.Lock()
        self._active_contexts: set[str] = set()
        self._contexts_lock = threading.Lock()
        self._proxy_relays: set[HTTPProxyRelay] = set()
        self._download_dirs: set[str] = set()
        self.proxy_resolver = None
        self._last_http_renew: dict[str, float] = {}
        self._log = None
        os.makedirs(cfg.profile_dir, exist_ok=True)

    def _ensure_local(self):
        local = getattr(self, "_local", None)
        if local is None:
            local = threading.local()
            self._local = local
        return local

    @property
    def page(self) -> CDP | None:
        return getattr(self._ensure_local(), "page", None)

    @page.setter
    def page(self, val: CDP | None):
        self._ensure_local().page = val

    @property
    def current_acc_id(self) -> str | None:
        return getattr(self._ensure_local(), "current_acc_id", None)

    @current_acc_id.setter
    def current_acc_id(self, val: str | None):
        self._ensure_local().current_acc_id = val

    @property
    def current_context_id(self) -> str | None:
        return getattr(self._ensure_local(), "current_context_id", None)

    @current_context_id.setter
    def current_context_id(self, val: str | None):
        self._ensure_local().current_context_id = val

    # ---------------- ----------------
    def _debug_url(self):
        return f"http://127.0.0.1:{self.cfg.cdp_port}/json/version"

    def start(self):
        with self._start_lock:
            if self.proc and self.proc.poll() is None and self.browser:
                return
            env = dict(os.environ)
            env.setdefault("HOME", self.cfg.home_dir)
            env["PATH"] = (self.cfg.extra_path + os.pathsep + env.get("PATH", "")) if self.cfg.extra_path else env.get("PATH", "")
            headless_env = os.environ.get("MUSE2API_HEADLESS", "").strip().lower()
            visible_env = os.environ.get("MUSE_VISIBLE_BROWSER", "").strip().lower()
            visible_browser = (visible_env in ("1", "true", "yes", "on")) or (headless_env in ("0", "false", "no", "off"))
            global_proxy = os.environ.get("MUSE_GLOBAL_PROXY", "").strip()
            args = [
                self.cfg.chromium,
                *([] if visible_browser else ["--headless=new", "--disable-gpu"]),
                *([f"--proxy-server={global_proxy}", "--proxy-bypass-list=127.0.0.1;localhost;::1"] if global_proxy else []),
                "--no-sandbox",
                "--disable-dev-shm-usage", "--disable-background-networking",
                "--disable-background-timer-throttling",
                "--disable-backgrounding-occluded-windows",
                "--disable-renderer-backgrounding",
                "--no-first-run", "--no-default-browser-check",
                "--disable-extensions",
                "--disable-component-extensions-with-background-pages",
                "--disable-default-apps",
                "--disable-sync",
                "--disable-translate",
                "--mute-audio",
                "--disable-notifications",
                "--disk-cache-size=1",
                "--media-cache-size=1",
                "--renderer-process-limit=2",
                "--lang=en-US", "--accept-lang=en-US",
                "--autoplay-policy=no-user-gesture-required",
                "--window-size=1280,820" if visible_browser else "--window-size=1440,2400",
                f"--remote-debugging-port={self.cfg.cdp_port}",
                "--remote-allow-origins=*",
                f"--user-data-dir={self.cfg.profile_dir}",
                "about:blank",
            ]
            # CDP
            if not self.proc:
                try:
                    v = http_json(self._debug_url(), timeout=1)
                    if v and "webSocketDebuggerUrl" in v:
                        self.browser = CDP(v["webSocketDebuggerUrl"], timeout=180)
                        return
                except Exception:
                    pass

            
            for lock_name in ("SingletonLock", "SingletonSocket", "SingletonCookie"):
                lp = os.path.join(self.cfg.profile_dir, lock_name)
                if os.path.exists(lp) or os.path.islink(lp):
                    try:
                        os.unlink(lp)
                    except Exception:
                        pass

            if self.proc is not None or getattr(self, "_log", None) is not None:
                self._reap_proc()

            os.makedirs(self.cfg.data_dir, exist_ok=True)
            self._log = open(os.path.join(self.cfg.data_dir, "chromium.log"), "ab", buffering=0)
            cwd_dir = self.cfg.home_dir if (self.cfg.home_dir and os.path.isdir(self.cfg.home_dir)) else None
            self.proc = subprocess.Popen(args, stdout=self._log, stderr=subprocess.STDOUT,
                                         env=env, cwd=cwd_dir)
            last = None
            for _ in range(90):
                try:
                    v = http_json(self._debug_url(), timeout=2)
                    self.browser = CDP(v["webSocketDebuggerUrl"], timeout=180)
                    return
                except Exception as exc:  # noqa: BLE001
                    last = exc
                    time.sleep(1)
            self._reap_proc()
            raise MuseGenerationError(f"Chromium failed to start: {last}")

    def _reap_proc(self, terminate_timeout: float = 10, kill_timeout: float = 5):
        proc = self.proc
        self.proc = None
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=terminate_timeout)
            except Exception:  # noqa: BLE001
                try:
                    proc.kill()
                except Exception:  # noqa: BLE001
                    pass
                try:
                    proc.wait(timeout=kill_timeout)
                except Exception:  # noqa: BLE001
                    pass
        log_f = getattr(self, "_log", None)
        self._log = None
        if log_f is not None:
            try:
                log_f.close()
            except Exception:  # noqa: BLE001
                pass

    def stop(self):
        with self._start_lock:
            self._close_page()
            if self.browser:
                with self._contexts_lock:
                    for ctx_id in list(self._active_contexts):
                        try:
                            self.browser.send("Target.disposeBrowserContext", {"browserContextId": ctx_id})
                        except Exception:
                            pass
                    self._active_contexts.clear()
                try:
                    self.browser.close()
                except Exception:
                    pass
                self.browser = None
            self._reap_proc()
            with self._contexts_lock:
                relays = list(self._proxy_relays)
                self._proxy_relays.clear()
            for relay in relays:
                relay.close()
            with self._contexts_lock:
                download_dirs = list(self._download_dirs)
                self._download_dirs.clear()
            for directory in download_dirs:
                shutil.rmtree(directory, ignore_errors=True)

    # ---------------- ----------------
    @property
    def download_dir(self) -> str:
        return getattr(self._ensure_local(), "download_dir", None) or self.cfg.download_dir

    def _new_download_dir(self) -> str:
        os.makedirs(self.cfg.download_dir, exist_ok=True)
        directory = tempfile.mkdtemp(prefix="context-", dir=self.cfg.download_dir)
        self._ensure_local().download_dir = directory
        with self._contexts_lock:
            self._download_dirs.add(directory)
        return directory

    def _close_page(self):
        """Internal helper."""
        p = self.page
        ctx_id = self.current_context_id
        if p:
            try:
                p.close()
            except Exception:
                pass
            self.page = None
        if ctx_id and self.browser:
            try:
                self.browser.send("Target.disposeBrowserContext", {"browserContextId": ctx_id})
            except Exception:
                pass
            with self._contexts_lock:
                self._active_contexts.discard(ctx_id)
            self.current_context_id = None
        self.current_acc_id = None
        local = self._ensure_local()
        relay = getattr(local, "proxy_relay", None)
        if relay:
            relay.close()
            with self._contexts_lock:
                self._proxy_relays.discard(relay)
            local.proxy_relay = None
        local.proxy_config = None
        directory = getattr(local, "download_dir", None)
        if directory:
            shutil.rmtree(directory, ignore_errors=True)
            with self._contexts_lock:
                self._download_dirs.discard(directory)
            local.download_dir = None

    def _open_page(self, proxy: dict | None = None):
        """Create an isolated account context; never fall back to shared cookies."""
        if not self.browser:
            error = MuseProxyError if proxy else MuseGenerationError
            raise error("Browser disconnected; cannot create isolated context")
        page = None
        try:
            if proxy:
                relay = HTTPProxyRelay(proxy)
                self._ensure_local().proxy_relay = relay
                with self._contexts_lock:
                    self._proxy_relays.add(relay)
                res = self.browser.send("Target.createBrowserContext", {
                    "proxyServer": relay.url,
                    "proxyBypassList": "<-loopback>",
                })
            else:
                res = self.browser.send("Target.createBrowserContext")
            ctx_id = res.get("result", {}).get("browserContextId")
            if not ctx_id:
                raise MuseGenerationError("Chromium did not return an isolated browserContextId")
            self.current_context_id = ctx_id
            with self._contexts_lock:
                self._active_contexts.add(ctx_id)
            t_res = self.browser.send("Target.createTarget", {
                "url": "about:blank", "browserContextId": ctx_id,
            })
            target_id = t_res.get("result", {}).get("targetId")
            if not target_id:
                raise MuseGenerationError("Chromium did not return an isolated targetId")
            ws_url = f"ws://127.0.0.1:{self.cfg.cdp_port}/devtools/page/{target_id}"
            page = CDP(ws_url, timeout=180)
            page.send("Network.enable")
            page.send("Page.enable")
            page.send("Runtime.enable")
            page.send("Browser.setDownloadBehavior", {
                "behavior": "allow", "downloadPath": self._new_download_dir(),
                "browserContextId": ctx_id,
            })
            return page
        except Exception:
            if page:
                try:
                    page.close()
                except Exception:
                    pass
            self._close_page()
            error = MuseProxyError if proxy else MuseGenerationError
            raise error("Failed to create isolated browser context for account") from None

    @staticmethod
    def renew_session_http(cookies: dict, expires: dict | None = None,
                           wake_vm: bool = True, proxy: dict | None = None) -> dict:
        """Internal helper."""
        import requests
        with request_proxy_context(proxy) as proxy_options:
            cur_cookies = dict(cookies or {})
            cur_exp = dict(expires or {})
            headers = {
                "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/135.0.0.0 Safari/537.36",
                "Origin": "https://muse.ai",
                "Referer": "https://muse.ai/thread/new",
                "Sec-Fetch-Site": "same-origin",
                "Sec-Fetch-Mode": "cors",
                "Sec-Fetch-Dest": "empty",
                "Cookie": "; ".join(f"{k}={v}" for k, v in cur_cookies.items() if v),
            }
            try:
                r = requests.get("https://muse.ai/api/session", headers=headers,
                                 timeout=12, allow_redirects=False, **proxy_options)
            except requests.RequestException as exc:
                # URL
                if proxy:
                    raise MuseProxyError(
                        f"Proxy request failed ({type(exc).__name__}); check proxy connection/auth") from None
                raise MuseGenerationError(
                    f"/api/session network request failed ({type(exc).__name__}); check network/proxy") from None
            if proxy and r.status_code == 407:
                raise MuseProxyError("Proxy authentication failed (HTTP 407); check proxy credentials")
            if r.status_code == 401:
                raise MuseAuthError("Session auth failed (/api/session HTTP 401); re-import cookies after logging in")
            if r.status_code != 200:
                hint = ("Access denied; check egress IP/region restrictions (cookies may still be valid)"
                        if r.status_code == 403 else "Upstream request failed; retry later and check network")
                raise MuseGenerationError(f"/api/session HTTP {r.status_code}: {hint}")
            try:
                sj = r.json()
            except ValueError:
                raise MuseGenerationError("/api/session HTTP 200 returned non-JSON; session unconfirmed") from None
            if not isinstance(sj, dict):
                raise MuseGenerationError("/api/session HTTP 200 did not return an assigned session; check account/workspace")
            # A genuine session answer may rotate credentials even when no workspace is
            # assigned. Harvest Set-Cookie before evaluating the workspace status.
            rotated = False
            for c in r.cookies:
                if c.value:
                    if cur_cookies.get(c.name) != c.value:
                        rotated = True
                    cur_cookies[c.name] = c.value
                if c.expires:
                    cur_exp[c.name] = int(float(c.expires))
            if sj.get("status") != "assigned":
                status = sj.get("status")
                raise MuseSessionUnavailable(
                    f"/api/session HTTP 200 returned unassigned session (status={status}); "
                    f"workspace unassigned; kept rotated cookies",
                    cur_cookies, cur_exp, rotated)
            vm_id = sj.get("vm_id")
            vm_state = sj.get("vm_state")
            wake_ok = False
            wake_requested = False
            if wake_vm and vm_id and vm_state != "DISABLED":
                try:
                    headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in cur_cookies.items() if v)
                    rw = requests.post("https://muse.ai/api/hatch/vm/wake", headers=headers, json={
                        "vm_id": vm_id,
                        "retry_count": 0,
                        "connect_attempt_id": str(uuid.uuid4()),
                    }, timeout=8, allow_redirects=False, **proxy_options)
                    if proxy and rw.status_code == 407:
                        raise MuseProxyError("Proxy auth failed (HTTP 407) during VM wake")
                    wake_requested = rw.status_code == 200
                    for c in rw.cookies:
                        if c.value:
                            cur_cookies[c.name] = c.value
                        if c.expires:
                            cur_exp[c.name] = int(float(c.expires))
                    headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in cur_cookies.items() if v)
                    if wake_requested:
                        # HTTP 200 acknowledges the request; only session state confirms the VM woke.
                        verify = requests.get("https://muse.ai/api/session", headers=headers,
                                              timeout=12, allow_redirects=False, **proxy_options)
                        if proxy and verify.status_code == 407:
                            raise MuseProxyError("Proxy auth failed (HTTP 407) during VM status check")
                        for c in verify.cookies:
                            if c.value:
                                cur_cookies[c.name] = c.value
                            if c.expires:
                                cur_exp[c.name] = int(float(c.expires))
                        if verify.status_code == 200:
                            verified_session = verify.json()
                            if isinstance(verified_session, dict) and verified_session.get("status") == "assigned":
                                vm_state = verified_session.get("vm_state") or vm_state
                                wake_ok = vm_state == "RUNNING"
                except MuseProxyError:
                    raise
                except requests.RequestException as exc:
                    if proxy:
                        raise MuseProxyError(
                            f"VM wake/check via proxy failed ({type(exc).__name__})") from None
                except Exception:
                    pass
            return {
                "ok": sj.get("status") == "assigned",
                "status": sj.get("status"),
                "vm_id": vm_id,
                "vm_state": vm_state,
                "wake_ok": wake_ok,
                "wake_requested": wake_requested,
                "cookies": cur_cookies,
                "cookies_exp": cur_exp,
            }

    def _apply_cookies(self, page: CDP, cookies: dict, expires: dict | None = None):
        """Internal helper."""
        try:
            page.send("Network.clearBrowserCookies")
        except Exception:
            pass
        now = time.time()
        for name, value in cookies.items():
            if not value:
                continue
            exp = (expires or {}).get(name)
            try:
                exp_val = float(exp) if exp and float(exp) > now + 3600 else (now + 7 * 86400)
            except (TypeError, ValueError):
                exp_val = now + 7 * 86400
            for dom in (".muse.ai", "muse.ai"):
                params = {
                    "name": name,
                    "value": value,
                    "domain": dom,
                    "path": "/",
                    "secure": True,
                    "expires": exp_val,
                }
                try:
                    page.send("Network.setCookie", params)
                except Exception:  # noqa: BLE001
                    pass

    def read_cookies(self) -> dict[str, dict]:
        """Internal helper."""
        if not self.page:
            return {}
        try:
            msg = self.page.send("Network.getCookies",
                                 {"urls": [self.cfg.site_url]}, timeout=20)
        except Exception:  # noqa: BLE001
            return {}
        out: dict[str, dict] = {}
        for c in (msg.get("result", {}).get("cookies") or []):
            name = c.get("name")
            if not name:
                continue
            try:
                exp = int(float(c.get("expires", -1)))
            except (TypeError, ValueError):
                exp = -1
            out[name] = {"value": c.get("value", ""), "expires": exp}
        return out

    def _wait_ws_ready(self, page: CDP, timeout: float = 15.0) -> bool:
        """Internal helper."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                st = page.js("""(function(){
                    if (document.readyState === 'loading') return 'loading';
                    var ta = document.querySelector('textarea');
                    if (!ta) return 'no-ta';
                    var b = document.body ? (document.body.innerText || '') : '';
                    if (b.indexOf('Connecting...') !== -1) return 'connecting';
                    // Empty composers may not render Send until text has been entered.
                    if (ta.disabled) return 'input-disabled';
                    return 'ready';
                })()""")
                if st == "ready":
                    return True
            except Exception:
                pass
            time.sleep(0.1)
        return False

    def _dismiss_popups(self):
        """'Get the Muse Google Chrome extension' gibi tanitim kartlarini otomatik kapatir."""
        if not self.page:
            return
        try:
            self.page.js("""(function(){
                var cards = [].slice.call(document.querySelectorAll('div, section, aside'));
                for (var i = 0; i < cards.length; i++) {
                    var el = cards[i];
                    var txt = (el.innerText || '');
                    if ((txt.indexOf('Chrome extension') !== -1 || txt.indexOf('Add to Chrome') !== -1)
                        && txt.length < 400) {
                        var btns = el.querySelectorAll('button');
                        for (var j = 0; j < btns.length; j++) {
                            var b = btns[j];
                            var bt = (b.innerText || '').trim().toLowerCase();
                            var al = (b.getAttribute('aria-label') || '').toLowerCase();
                            if (bt === '' || bt === '×' || bt === 'x' || al.indexOf('close') !== -1 || al.indexOf('dismiss') !== -1) {
                                b.click();
                                return 'closed';
                            }
                        }
                    }
                }
                return '';
            })()""")
        except Exception:
            pass

    def reset_thread(self, for_chat: bool = False):
        """Internal helper."""
        if not self.page:
            return
        self._dismiss_popups()
        try:
            needs_nav = self.page.js("""(function(forChat){
                var d = document.querySelector('[role="dialog"]');
                if (d) {
                    var b = d.querySelector('button[aria-label*="close" i], button');
                    if (b) b.click();
                }
                var scope = document.querySelector('main,[class*="chat-scroll"],[class*="hatch-chat-scroll"]') || document.body;
                var bubbleCount = scope ? scope.querySelectorAll('div[class*="hatch-chat-groupable-bubble"]').length : 0;
                var hasAtts = document.querySelectorAll('[data-testid^="hatch-chat-attachment-presentation-"]').length > 0;
                var hasStop = !!(document.querySelector('[data-testid="hatch-composer-stop-button"]')
                    || document.querySelector('button[aria-label*="Stop" i]')
                    );
                var bodyTxt = document.body ? (document.body.innerText || '') : '';
                var hasStuck = bodyTxt.indexOf('Still sending') !== -1 || bodyTxt.indexOf('Connecting...') !== -1;
                if (hasStop || hasStuck || hasAtts) return true;
                if (forChat) {
                    return bubbleCount >= 24;
                }
                return (window.location.pathname !== '/thread/new') || bubbleCount > 0;
            })(%s)""" % ("true" if for_chat else "false"))
            if needs_nav:
                self.page.send("Page.navigate", {"url": "https://muse.ai/thread/new"})
                t_end = time.time() + 25.0
                while time.time() < t_end:
                    time.sleep(0.15)
                    ready = self.page.js("""(function(){
                        var ta = document.querySelector('textarea');
                        return document.readyState === 'complete'
                            && !!ta && ta.getClientRects().length > 0
                            && document.querySelectorAll('div[class*="hatch-chat-groupable-bubble"]').length === 0;
                    })()""")
                    if ready:
                        break
                self._wait_ws_ready(self.page, timeout=15.0)
        except Exception:
            pass

    # Set by the app: persist cookies that muse.ai rotated during an engine-side renewal.
    cookie_sink = None

    def _report_rotated_cookies(self, account_id, cookies: dict, expires: dict | None):
        sink = self.cookie_sink
        if not (sink and account_id and cookies):
            return
        try:
            sink(account_id, dict(cookies), dict(expires or {}))
        except Exception as e:  # noqa: BLE001
            log.warning("Failed to persist rotated cookies for %s: %s", account_id, e)

    def ensure_page(self, cookies: dict, expires: dict | None = None, account_id: str | None = None):
        resolver = getattr(self, "proxy_resolver", None)
        local = self._ensure_local()
        # A lease snapshots routing; a concurrent config edit must never change its exit.
        proxy = copy.deepcopy(local.proxy_snapshot if hasattr(local, "proxy_snapshot")
                              else resolver(account_id) if resolver and account_id else None)
        if (self.page is not None
                and getattr(self._ensure_local(), "proxy_config", None) == proxy
                and (account_id is None or getattr(self, "current_acc_id", None) == account_id)):
            try:
                if self.page.js("!!document.querySelector('textarea')") and self._wait_ws_ready(self.page, timeout=8.0):
                    return self.page
            except Exception:
                pass
        self._close_page()
        # HTTP 10 /api/session
        last_map = getattr(self, "_last_http_renew", None)
        if last_map is None:
            last_map = {}
            self._last_http_renew = last_map
        now_ts = time.time()
        if not account_id or (now_ts - last_map.get(account_id, 0) > 600):
            try:
                renewed = self.renew_session_http(cookies, expires, wake_vm=True,
                                                  **({"proxy": proxy} if proxy else {}))
                if renewed.get("cookies"):
                    cookies = renewed["cookies"]
                if renewed.get("cookies_exp"):
                    expires = renewed["cookies_exp"]
                if account_id:
                    last_map[account_id] = now_ts
            except (MuseAuthError, MuseProxyError):
                raise
            except MuseSessionUnavailable as e:
                if e.cookies:
                    cookies = e.cookies
                    expires = e.cookies_exp or expires
                    if e.rotated:
                        self._report_rotated_cookies(account_id, cookies, expires)
                if account_id:
                    last_map[account_id] = now_ts
                log.warning("Pre-renew /api/session unassigned (continuing with %s cookies): %s",
                            "rotated" if e.rotated else "existing", e)
            except Exception as e:
                log.warning("Pre-renew /api/session failed (continuing with browser): %s", e)

        page = self._open_page(proxy=proxy) if proxy else self._open_page()
        self.page = page  # Cleanup must also own pages that never become ready.
        self._ensure_local().proxy_config = proxy
        self._apply_cookies(page, cookies, expires)
        page.send("Page.navigate", {"url": "https://muse.ai/thread/new"})
        if self._wait_ws_ready(page, timeout=self.cfg.login_wait):
            self.current_acc_id = account_id
            return page
        try:
            body = (page.js("document.body ? document.body.innerText.slice(0,1200) : ''") or "").lower()
        except Exception:
            body = ""
        self._close_page()
        if proxy and re.search(r"err_(?:proxy|tunnel)|proxy authentication", body, re.I):
            raise MuseProxyError("Account proxy browser connection failed; check proxy node/credentials")
        if "connecting..." in body:
            raise MuseGenerationError("Page gateway timed out (Connecting...); rotating account")
        # Distinguish an expired session from a page that never became ready.
        if re.search(r"log in|sign in|create an account|use another account", body):
            raise MuseAuthError("Session logged out by muse.ai (expired or security check); "
                                "please re-import cookies via the browser extension")
        raise MuseGenerationError("muse.ai page load timed out (chat input not found); check network and retry")

    def close_current_page(self):
        """Internal helper."""
        self._close_page()

    def refresh(self, cookies: dict, expires: dict | None = None, account_id: str | None = None):
        self._close_page()
        return self.ensure_page(cookies, expires, account_id=account_id)

    # ---------------- Settings ----------------
    # muse.ai Settings → Settings →
    # General → Usage
    #   Free plan
    #   Weekly limit resets on Sep 30
    #   1% used
    #   Additional tokens / Never expires / 0% used (2B tokens left)
    def _click_point(self, x: int, y: int):
        for t in ("mousePressed", "mouseReleased"):
            self.page.send("Input.dispatchMouseEvent",
                           {"type": t, "x": x, "y": y,
                            "button": "left", "clickCount": 1})

    _CLICK_JS = (
        "(function(){var sel=%s;"
        "var b=[...document.querySelectorAll(sel)]"
        ".filter(function(x){return x.offsetParent!==null;})[0];"
        "if(!b)return null;var r=b.getBoundingClientRect();"
        "return JSON.stringify({x:Math.round(r.x+r.width/2),"
        "y:Math.round(r.y+r.height/2)});})()")

    _QUOTA_SETTINGS_JS = r"""(() => {
        const visible = e => e.getClientRects().length > 0
            && getComputedStyle(e).visibility !== 'hidden';
        const labels = ['Settings', 'Ayarlar'];
        const b = [...document.querySelectorAll('[data-testid="hatch-dock-more"]')].find(visible)
            || [...document.querySelectorAll('button,[role=button]')].find(e =>
                visible(e) && labels.includes((e.getAttribute('aria-label') || '').trim()));
        if (!b) return null;
        b.scrollIntoView({block:'center', inline:'center'});
        const r = b.getBoundingClientRect();
        return JSON.stringify({x:Math.round(r.x+r.width/2),y:Math.round(r.y+r.height/2)});
    })()"""

    _QUOTA_MENU_JS = r"""(() => {
        const visible = e => e.getClientRects().length > 0
            && getComputedStyle(e).visibility !== 'hidden';
        const labels = ['Settings', 'Ayarlar'];
        const exact = e => labels.includes((e.textContent || '').trim());
        // Menu items may include a shortcut suffix (e.g. SettingsCtrl+,).
        const b = [...document.querySelectorAll('[role=menuitem]')].find(e =>
            visible(e) && (exact(e) || [...e.querySelectorAll('span,div')].some(exact)))
            || [...document.querySelectorAll('[role=menu] button,[role=menu] span,[role=menu] div')]
                .find(e => visible(e) && exact(e));
        if (!b) return null;
        b.scrollIntoView({block:'center', inline:'center'});
        const r = b.getBoundingClientRect();
        return JSON.stringify({x:Math.round(r.x+r.width/2),y:Math.round(r.y+r.height/2)});
    })()"""

    _QUOTA_DIALOG_JS = r"""(() => {
        const d = [...document.querySelectorAll('[role=dialog],[aria-modal=true]')]
            .find(e => e.getClientRects().length > 0 && getComputedStyle(e).visibility !== 'hidden');
        return d ? (d.innerText || '') : '';
    })()"""

    def _quota_click(self, expr: str, error: str, timeout: float = 8.0):
        deadline = time.monotonic() + timeout
        while True:
            raw = self.page.js(expr)
            if raw:
                pt = json.loads(raw)
                self._click_point(pt['x'], pt['y'])
                return
            if time.monotonic() >= deadline:
                raise MuseGenerationError(error)
            time.sleep(0.15)

    def _dismiss_quota_ui(self):
        # A failed lookup can leave a menu open; clean up menus and dialogs.
        for _ in range(2):
            for typ in ('keyDown', 'keyUp'):
                self.page.send('Input.dispatchKeyEvent',
                               {'type': typ, 'key': 'Escape', 'code': 'Escape',
                                'windowsVirtualKeyCode': 27, 'nativeVirtualKeyCode': 27})
            time.sleep(0.1)  # Let the UI finish closing before the next interaction.

    def quick_quota_on_current_page(self, timeout: float = 8.0, settle: float = 0.0) -> dict | None:
        """Zaten acik olan sicak sekmede sayfayi kapatmadan Ctrl+, (gerekirse Settings ikonu) ile kota okur ve Esc ile kapatir."""
        if not self.page:
            return None
        try:
            if settle > 0:
                time.sleep(settle)
            self._dismiss_popups()
            try:
                self.page.js("document.activeElement && document.activeElement.blur && document.activeElement.blur()")
            except Exception:
                pass
            self.page.send("Input.dispatchKeyEvent", {
                "type": "keyDown", "modifiers": 2, "key": ",",
                "code": "Comma", "windowsVirtualKeyCode": 188,
            })
            self.page.send("Input.dispatchKeyEvent", {
                "type": "keyUp", "modifiers": 2, "key": ",",
                "code": "Comma", "windowsVirtualKeyCode": 188,
            })
            t0 = time.monotonic()
            deadline = t0 + timeout
            tried_click = False
            while time.monotonic() < deadline:
                time.sleep(0.25)
                raw = self.page.js(self._QUOTA_DIALOG_JS) or ""
                if raw:
                    parsed = self._parse_quota(raw)
                    if parsed.get("found"):
                        return parsed
                if not tried_click and (time.monotonic() - t0) >= min(3.2, timeout * 0.4):
                    tried_click = True
                    try:
                        self.page.js(self._QUOTA_SETTINGS_JS)
                        time.sleep(0.5)
                        self.page.js(self._QUOTA_MENU_JS)
                    except Exception:
                        pass
            return None
        except Exception:  # noqa: BLE001
            return None
        finally:
            try:
                self._dismiss_quota_ui()
            except Exception:  # noqa: BLE001
                pass

    def quota(self, cookies: dict, expires: dict | None = None,
              account_id: str | None = None) -> dict:
        """Read one account's quota in a fresh, disposable browser context."""
        # Muse's Settings menu can remain in a half-closed React state after a read.
        # A disposable context is slower, but prevents consecutive reads from
        # inheriting stale UI and keeps account cookies strictly isolated.
        self._close_page()
        try:
            self.ensure_page(cookies, expires, account_id=account_id)
            time.sleep(5.0)
            # Once Ctrl+, kisayoluyla dogrudan Settings penceresini acmayi dene (en hizli ve dile bagimsiz)
            self.page.send("Input.dispatchKeyEvent", {
                "type": "keyDown", "modifiers": 2, "key": ",",
                "code": "Comma", "windowsVirtualKeyCode": 188,
            })
            self.page.send("Input.dispatchKeyEvent", {
                "type": "keyUp", "modifiers": 2, "key": ",",
                "code": "Comma", "windowsVirtualKeyCode": 188,
            })
            time.sleep(1.5)
            if not (self.page.js(self._QUOTA_DIALOG_JS) or "").strip():
                self._quota_click(self._QUOTA_SETTINGS_JS, 'Settings button not found', timeout=14.0)
                try:
                    self._quota_click(self._QUOTA_MENU_JS, 'Settings menu did not show recognizable items', timeout=8.0)
                except MuseGenerationError:
                    # Yavas VPN'de ilk tiklama React menuyu acamadiysa bir kez daha dene
                    time.sleep(1.5)
                    self._quota_click(self._QUOTA_SETTINGS_JS, 'Settings button not found', timeout=14.0)
                    self._quota_click(self._QUOTA_MENU_JS, 'Settings menu did not show recognizable items', timeout=14.0)
            deadline = time.monotonic() + 18.0
            while True:
                parsed = self._parse_quota(self.page.js(self._QUOTA_DIALOG_JS) or '')
                if parsed['found']:
                    return parsed
                if time.monotonic() >= deadline:
                    raise MuseGenerationError('Quota panel returned no valid usage; cached value kept')
                time.sleep(0.2)
        finally:
            self._close_page()

    @staticmethod
    def _parse_quota(txt: str) -> dict:
        """Parse English, traditional Chinese and simplified Chinese usage text."""
        normalized = unicodedata.normalize('NFKC', txt or '')
        lines = [ln.strip() for ln in normalized.splitlines() if ln.strip()]
        # Avoid unrelated account/profile text before the Usage section.
        start = next((i + 1 for i, ln in enumerate(lines)
                      if ln.lower() in ('usage', 'kullanım', 'kullanim')), 0)
        lines = lines[start:]
        end = next((i for i, ln in enumerate(lines)
                    if ln.lower() in ('language', 'dil')), len(lines))
        lines = lines[:end]
        out: dict = {'raw': '\n'.join(lines[:40])}
        for ln in lines:
            if re.fullmatch(r'.{1,60}?(?:\s+plan|planı|plani)', ln, re.I):
                out['plan'] = ln
                break
        text = '\n'.join(lines)
        reset = re.search(r'Weekly limit resets? on ([^\n]+)', text, re.I)
        if not reset:
            reset = re.search(r'Haftal[ıi]k\s+(?:limit|s[ıi]n[ıi]r)\s+([^\n]+?)\s+(?:tarihinde\s+)?s[ıi]f[ıi]rlan[ıi]r', text, re.I)
        if not reset:
            reset = re.search(
                r'(?:Weekly\s+limit|Haftalık\s+limit)[^\n]*?(?:resets?|yenilenir)\s*(?:on\s+)?([^\n]+)', text)
        if reset:
            out['weekly_reset'] = reset.group(1).strip()

        extra_at = next((i for i, ln in enumerate(lines) if re.match(
            r'^(?:(?:Additional|Extra)\s+tokens|Ek\s+(?:token|jeton))',
            ln, re.I)), len(lines))

        def percentage(line):
            m = re.search(r'(\d+(?:\.\d+)?)\s*%\s*(?:used\b|kullan[ıi]ld[ıi])', line, re.I)
            if not m:
                m = re.search(r'%\s*(\d+(?:\.\d+)?)\s*(?:kullan[ıi]ld[ıi]|used\b)', line, re.I)
            if not m:
                m = None
            if not m:
                return None
            value = float(m.group(1))
            if not 0 <= value <= 100:
                return None
            return int(value) if value.is_integer() else value

        for ln in lines[:extra_at]:
            value = percentage(ln)
            if value is not None:
                out['weekly_used_pct'] = value
                break
        for ln in lines[extra_at:]:
            value = percentage(ln)
            if value is not None:
                out['extra_used_pct'] = value
                left = re.search(r'\(([^)]+)\)', ln)
                if left:
                    out['extra_left'] = left.group(1).strip()
                break
        if re.search(r'Never expires|Asla sona ermez|S[üu]resi dolmaz', text, re.I):
            out['extra_expires'] = 'never'
        # A plan label alone is not a successful quota read. Preserve old cache.
        out['found'] = 'weekly_used_pct' in out
        return out

    # ---------------- ----------------
    _ATT_JS = (
        "(function(){"
        "var list = []; var seen = new Set();"
        "function addEl(el, tid){"
        "  if(!el || seen.has(el)) return;"
        "  seen.add(el);"
        "  if(el.closest('form, [class*=chat-user-bubble], [class*=\"group/msg\"]')) return;"
        "  var v = el.querySelector('video') || (el.tagName === 'VIDEO' ? el : null);"
        "  var img = el.querySelector('img') || (el.tagName === 'IMG' ? el : null);"
        "  var isVid = (tid || '').includes('video') || !!v;"
        "  var primary = isVid ? (v || img) : (img || v);"
        "  var src = primary ? (primary.currentSrc || primary.src || '') : '';"
        "  if(src && !seen.has(src)){"
        "    seen.add(src);"
        "    list.push({"
        "      tid: tid || el.getAttribute('data-testid') || (isVid ? 'video' : 'image'),"
        "      hasVideo: !!v,"
        "      hasImg: !!img,"
        "      src: src,"
        "      vSrc: v ? (v.currentSrc || v.src || '') : '',"
        "      iSrc: img ? (img.currentSrc || img.src || '') : '',"
        "      w: primary ? (primary.videoWidth || primary.naturalWidth || 0) : 0,"
        "      h: primary ? (primary.videoHeight || primary.naturalHeight || 0) : 0"
        "    });"
        "  }"
        "}"
        "document.querySelectorAll('[data-testid^=\"hatch-chat-attachment-presentation-\"]').forEach(function(a){ addEl(a, a.getAttribute('data-testid')); });"
        "document.querySelectorAll('div[class*=\"hatch-agent-bubble-bg\"] img, div[class*=\"hatch-agent-bubble-bg\"] video').forEach(function(m){"
        "  var s = m.currentSrc || m.src || '';"
        "  if(s && !s.includes('avatar') && !s.includes('emoji')) addEl(m.parentElement || m, 'agent-media');"
        "});"
        "return JSON.stringify(list);"
        "})()"
    )

    def attachments(self) -> list[dict]:
        try:
            raw = self.page.js(self._ATT_JS)
            return json.loads(raw) if raw else []
        except Exception:  # noqa: BLE001
            return []

    # ---------------- ----------------
    # + Send
    # Send React state ——
    # React DOM value
    _SEND_BUTTON_JS = r"""(function(){
        function visible(e){
            return e.getClientRects().length > 0
                && getComputedStyle(e).visibility !== 'hidden';
        }
        var ta = document.activeElement;
        if (!ta || !ta.matches('textarea') || !visible(ta)) {
            ta = Array.from(document.querySelectorAll('textarea')).find(visible);
        }
        if (!ta) return null;
        var label = /^(?:send(?:\s+message)?)$/i;
        var testId = /^(?:hatch-composer-send-button|composer-send-button|send-button)$/i;
        function isSend(b){
            // The Send button itself uses the bg-chat-user-bubble color class.
            // Exclude message containers, not buttons carrying that color token.
            if (!visible(b) || b.closest('aside,nav,[role="navigation"],'
                + 'div[class*="chat-user-bubble"],div[class*="group/msg"],'
                + 'div[class*="hatch-chat-groupable-bubble"]')) return false;
            return label.test((b.getAttribute('aria-label') || '').trim())
                || testId.test((b.getAttribute('data-testid') || '').trim())
                || label.test((b.innerText || '').trim());
        }
        // Search the nearest composer first. Never search the whole document:
        // a history preview may itself contain "send", "Resend" or "Send feedback".
        for (var r = ta.parentElement; r && r !== document.body; r = r.parentElement) {
            var b = Array.from(r.querySelectorAll('button,[role="button"]')).find(isSend);
            if (b) return b;
            if (r.matches('form,main,[role="main"]')) break;
        }
        return null;
    })()"""
    _SEND_DISABLED_JS = (
        "b.disabled || b.matches(':disabled')"
        " || b.getAttribute('aria-disabled') === 'true' || b.closest('[inert]')"
    )
    _SEND_STATE_JS = (
        "(function(){var ta=document.querySelector('textarea');"
        "var b=" + _SEND_BUTTON_JS + ";"
        "return JSON.stringify({v:ta?ta.value:'',btn:b?("
        + _SEND_DISABLED_JS + "?2:1):0});})()"
    )
    _CLICK_SEND_JS = (
        "(function(){var b=" + _SEND_BUTTON_JS + ";"
        "if(!b)return 'no-button';"
        "if(" + _SEND_DISABLED_JS + ")return 'disabled';"
        "try{b.dispatchEvent(new PointerEvent('pointerdown',{bubbles:true}));}catch(e){}"
        "try{b.dispatchEvent(new MouseEvent('mousedown',{bubbles:true}));}catch(e){}"
        "try{b.dispatchEvent(new MouseEvent('mouseup',{bubbles:true}));}catch(e){}"
        "b.click();return 'clicked';})()"
    )

    def _send(self, prompt: str):
        # 1. textarea
        try:
            self.page.js("""(function(){
                var ta = document.querySelector('textarea');
                if (ta) {
                    ta.scrollIntoView({block: 'center', inline: 'nearest'});
                    ta.focus();
                }
            })()""")
        except Exception:
            pass
        time.sleep(0.1)

        rect = self.page.js(
            "(function(){var t=document.querySelector('textarea');if(!t)return null;"
            "var r=t.getBoundingClientRect();"
            "return JSON.stringify({x:Math.round(r.left+r.width/2),"
            "y:Math.round(r.top+r.height/2)});})()")
        if not rect:
            raise MuseGenerationError("Chat textarea not found")
        c = json.loads(rect)
        for t in ("mousePressed", "mouseReleased"):
            self.page.send("Input.dispatchMouseEvent",
                           {"type": t, "x": c["x"], "y": c["y"],
                            "button": "left", "clickCount": 1})
        time.sleep(0.1)

        # React 18 setter input/change
        # DeepSeek/Codex 100KB+ setter <1s Input.insertText
        _SETTER_JS = (
            "(function(t){var ta=document.querySelector('textarea');"
            "if(!ta) return 0;"
            "ta.focus();"
            "var s=Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set;"
            "s.call(ta,t);"
            "ta.dispatchEvent(new Event('input',{bubbles:true}));"
            "ta.dispatchEvent(new Event('change',{bubbles:true}));"
            "return (ta.value||'').length;})(%s)")
        val_len = self.page.js(_SETTER_JS % json.dumps(prompt)) or 0
        if not val_len and len(prompt) < 500:
            self.page.send("Input.insertText", {"text": prompt})
            self.page.js(_SETTER_JS % json.dumps(prompt))

        # 0.8s
        clicked = "no-button"
        t_deadline = time.time() + 0.8
        while time.time() < t_deadline:
            res = self._click_send()
            if res == "clicked":
                time.sleep(0.22)
                try:
                    if self.page.js("!(document.querySelector('textarea')||{value:''}).value"):
                        clicked = "clicked"
                        break
                except Exception:
                    clicked = "clicked"
                    break
            time.sleep(0.06)

        if clicked != "clicked":
            # Enter (modifiers=0) Ctrl+Enter (modifiers=2)
            for combo in ({}, {"modifiers": 2}):
                for t in ("keyDown", "char", "keyUp"):
                    params = {"type": t, "key": "Enter", "code": "Enter",
                              "windowsVirtualKeyCode": 13, "nativeVirtualKeyCode": 13,
                              "modifiers": combo.get("modifiers", 0)}
                    if t == "char":
                        params["text"] = "\r"
                        params["unmodifiedText"] = "\r"
                    self.page.send("Input.dispatchKeyEvent", params)
                time.sleep(0.35)
                try:
                    if self.page.js("!(document.querySelector('textarea')||{value:''}).value"):
                        clicked = "enter-sent"
                        break
                except Exception:
                    pass
        time.sleep(0.15)
        return clicked

    def _composer_unsent(self) -> str:
        """Internal helper."""
        try:
            n = int(self.page.js(self._ATTACHED_COUNT_JS) or 0)
            t = int(self.page.js("(document.querySelector('textarea')||{value:''}).value.length") or 0)
        except Exception:  # noqa: BLE001
            return ""
        parts = []
        if n:
            parts.append("%d attachment(s)" % n)
        if t:
            parts.append("%d-char prompt" % t)
        return ", ".join(parts)

    def _click_send(self) -> str:
        """Internal helper."""
        try:
            return str(self.page.js(self._CLICK_SEND_JS))
        except Exception:  # noqa: BLE001
            return "error"

    # ---------------- ----------------
    def _last_attachment(self) -> dict | None:
        atts = self.attachments()
        return atts[-1] if atts else None

    def _scroll_bottom(self):
        """Internal helper."""
        try:
            self.page.js(
                "(function(){"
                "var els=[...document.querySelectorAll('*')].filter(function(e){"
                "var s=getComputedStyle(e);"
                "return (s.overflowY==='auto'||s.overflowY==='scroll')"
                "&&e.scrollHeight>e.clientHeight+100;});"
                "els.sort(function(a,b){return b.scrollHeight-a.scrollHeight;});"
                "if(els[0])els[0].scrollTop=els[0].scrollHeight;"
                "var s=document.scrollingElement||document.body;"
                "s.scrollTop=s.scrollHeight;"
                "var el=document.querySelector('textarea');"
                "if(el)el.scrollIntoView({block:'end'});return 1;})()")
        except Exception:  # noqa: BLE001
            pass

    def _wait_attachment(self, baseline_src: str, timeout: int, expect: str,
                         on_progress=None, base_agent_cnt: int = 0,
                         base_att_cnt: int = 0, stop_event=None, baseline_sources=None) -> dict | None:
        baseline_sources = set(baseline_sources or ()) | {baseline_src}
        deadline = time.time() + timeout
        t_start = time.time()
        stable_src, stable_n = "", 0
        last_txt, txt_stable = "", 0
        refusal_last, refusal_stable = "", 0
        seen_stop = False
        previous_state = None
        last_activity = t_start
        progress_sent = 0
        resent = False
        while time.time() < deadline:
            if stop_event is not None and stop_event.is_set():
                raise MuseGenerationError("Client disconnected; generation cancelled")
            time.sleep(0.6)
            self._scroll_bottom()
            atts = self.attachments()
            
            matching_atts = []
            for a in atts:
                tid = (a.get("tid") or "").lower()
                has_video = bool(a.get("hasVideo"))
                src = a.get("src") or ""
                v_src = a.get("vSrc") or ""
                if expect == "video":
                    # muse.ai renders video cards as [data-testid="hatch-chat-attachment-presentation-video"]
                    # containing either a <video> or a clickable <img> thumbnail (e.g. "0:05" badge)
                    # whose full MP4 loads inside the lightbox viewer upon clicking.
                    is_match = (
                        has_video
                        or bool(v_src)
                        or ("video" in tid)
                        or src.endswith((".mp4", ".webm", ".mov"))
                    )
                else:
                    is_match = ("image" in tid) or (not has_video and not src.endswith((".mp4", ".webm", ".mov")))
                if is_match:
                    matching_atts.append(a)

            att = matching_atts[-1] if matching_atts else None
            if att:
                src = att.get("src") or ""
                v_src = att.get("vSrc") or ""
                tid_l = (att.get("tid") or "").lower()
                w = att.get("w", 0) or 0
                h = att.get("h", 0) or 0
                if expect == "video":
                    check_src = v_src if v_src else (
                        src if (src.endswith((".mp4", ".webm", ".mov")) or "video" in tid_l) else ""
                    )
                else:
                    check_src = src
                if check_src and check_src not in baseline_sources:
                    if w > 0 and h > 0:
                        return att
                    if check_src == stable_src:
                        stable_n += 1
                    else:
                        stable_src, stable_n = check_src, 0
                    if stable_n >= 1:
                        return att
            elapsed = time.time() - t_start
            cur_cnt = base_agent_cnt
            cur_txt = ""
            has_stop = False
            tail = ""
            try:
                st_raw = self.page.js("""(function(){
                    var bs=[].slice.call(document.querySelectorAll('div[class*="hatch-chat-groupable-bubble"]'))
                        .filter(function(b){return /hatch-agent-bubble-bg/.test(b.className||'');});
                    var lastTxt = bs.length ? (bs[bs.length-1].innerText||'').trim() : '';
                    var hasStop = !!(document.querySelector('[data-testid="hatch-composer-stop-button"]')
                        || document.querySelector('button[aria-label*="Stop" i]')
                        );
                    var tail = document.body ? (document.body.innerText||'').slice(-1200) : '';
                    return JSON.stringify({cnt: bs.length, txt: lastTxt, stop: hasStop, tail: tail,
                        path: location.pathname || '', href: location.href || ''});
                })()""")
                st = json.loads(st_raw) if st_raw else {}
            except Exception:
                st = {}
            tail = st.get("tail") or ""
            cur_cnt = int(st.get("cnt") or 0)
            cur_txt = st.get("txt") or ""
            has_stop = bool(st.get("stop"))
            path = st.get("path") or ""
            seen_stop = seen_stop or has_stop
            state = (cur_cnt, cur_txt, len(atts), has_stop, path)
            if previous_state is None or state != previous_state:
                last_activity = time.time()
                previous_state = state

            if on_progress:
                milestone = 25 if seen_stop else 20
                if cur_cnt > base_agent_cnt:
                    milestone = 40
                if milestone > progress_sent:
                    try:
                        on_progress(milestone)
                        progress_sent = milestone
                    except Exception:
                        pass

            # Re-send once if the composer text did not submit after 25s
            if elapsed > 25.0 and cur_cnt == base_agent_cnt:
                unsent = self._composer_unsent()
                if unsent and not resent:
                    resent = True
                    log.warning("Prompt still in textarea after %.0fs (%s); clicking send again", elapsed, unsent)
                    self._click_send()
                elif unsent and elapsed > 60.0:
                    raise MuseGenerationError("Prompt was not sent (%s still in textarea); aborting and rotating account" % unsent)

            if self._media_quota_exhausted(tail) or (
                cur_cnt > base_agent_cnt and not has_stop and len(atts) <= base_att_cnt
                and self._media_quota_exhausted(cur_txt)
            ):
                clean_q = self._clean_model_text(cur_txt or tail)
                raise MuseQuotaExhaustedError(f"Account media/quota limit reached: {clean_q}")
            # A Stop button is also shown for messages never acknowledged by the gateway.
            if elapsed > 30.0 and cur_cnt == base_agent_cnt and re.search(
                    r"Still sending|Delivery not confirmed", tail, re.I):
                raise MuseGenerationError(
                    "Prompt delivery not confirmed (Still sending); aborting and retrying")

            refusal_source = cur_txt if cur_cnt > base_agent_cnt else (
                tail if seen_stop and not has_stop and elapsed > 20.0 else "")
            if refusal_source and not has_stop and len(atts) <= base_att_cnt and self._media_quota_exhausted(refusal_source):
                raise MuseQuotaExhaustedError(
                    f"Account media/quota limit reached: {self._clean_model_text(refusal_source)}")
            refusal = self._media_refusal_text(refusal_source, expect)
            if refusal and not has_stop and len(atts) <= base_att_cnt:
                if refusal == refusal_last:
                    refusal_stable += 1
                else:
                    refusal_last, refusal_stable = refusal, 0
                if refusal_stable >= 4 and elapsed > 8.0:
                    raise MuseModelRefusalError(f"Model did not generate media, returned text only: {refusal}")
            else:
                refusal_last, refusal_stable = "", 0

            if cur_cnt > base_agent_cnt and cur_txt and not has_stop and len(atts) <= base_att_cnt:
                # Media-status text can precede a real attachment; do not fail on it.
                is_media_report = self._media_status_pending(cur_txt)
                if not is_media_report:
                    if cur_txt == last_txt:
                        txt_stable += 1
                    else:
                        last_txt, txt_stable = cur_txt, 0
                    if txt_stable >= 15 and elapsed > 8.0:
                        clean = self._clean_model_text(cur_txt)
                        if self._media_quota_exhausted(cur_txt):
                            raise MuseQuotaExhaustedError(f"Account media/quota limit reached: {clean}")
                        if self._media_service_busy(cur_txt):
                            raise MuseServiceBusyError(
                                f"Muse media service temporarily unavailable (upstream overload/503): {clean}")
                        raise MuseModelRefusalError(
                            f"Model did not generate media, returned text only: {clean}")
                else:
                    txt_stable = 0
            else:
                txt_stable = 0

            # Muse accepted the click but never created a thread. Requiring a completed
            # Stop-button lifecycle, an idle page, no messages/attachments and /thread/new
            # avoids treating ordinary long video rendering as failure.
            if (expect == "video" and seen_stop and not has_stop
                    and path.rstrip("/").endswith("/thread/new")
                    and cur_cnt <= base_agent_cnt and len(atts) <= base_att_cnt
                    and elapsed >= 180.0 and time.time() - last_activity >= 90.0):
                raise MuseGenerationError(
                    "Muse did not create a video task thread; stopped waiting early")
        return None

    @staticmethod
    def _clean_model_text(text: str, limit: int = 240) -> str:
        clean = re.sub(r"\s+", " ", text or "").strip()
        return clean[:limit]

    @staticmethod
    def _media_status_pending(text: str) -> bool:
        """A success claim can precede an attachment; it is never delivery proof."""
        if re.search(
                r"(?:failed|unable)\s+to\s+(?:generate|create|render)|"
                r"(?:generation|rendering)\s+failed|"
                r"\b(?:not|never|hasn['’]t|wasn['’]t|isn['’]t)\s+(?:(?:be|been|successfully)\s+){0,3}"
                r"(?:generated|created|completed|ready)|"
                r"\b(?:no|without)\s+(?:video|clip|image|picture|animation)\b"
                r"[^.\n]{0,60}\b(?:generated|created|ready)|"
                r"\b(?:failed|cannot|can['’]t|could not|couldn['’]t|unable to)\b"
                r"[^.\n]{0,60}\b(?:generat(?:e|ed|ing)|creat(?:e|ed|ing)|render|provide|video|image)\b|"
                r"\b(?:video|image|render|upload)\b[^.\n]{0,32}\bfailed\b",
                text, re.I):
            return False
        return bool(re.search(
            r"\.(?:webp|png|jpe?g|mp4|webm)|imagine_media|deliverable|"
            r"generated\s+.*image|verified\s+generated|artifact|"
            r"^(?:successfully\s+generated|done\s+generating)(?:[!.,\s]|$)|"
            r"(?:video|image)\s+(?:has\s+been\s+)?generated|"
            r"generated\s+the\s+(?:video|image)|"
            r"\b(?:video|clip|image|picture|animation)\b[^.\n]{0,60}"
            r"\b(?:generated|created|rendered|completed|ready)\b|"
            r"\b(?:generated|created|rendered|completed)\b[^.\n]{0,32}"
            r"\b(?:video|clip|image|picture|animation)\b", text, re.I))

    # Muse's agent reports its own media-backend outages in prose, e.g.
    # "503" / "" / "video service is overloaded".
    _SERVICE_BUSY_RE = re.compile(
        r"(?:\b50[234]\b|overload|overloaded|busy|"
        r"service\s+(?:is\s+)?temporarily\s+unavailable|"
        r"temporarily\s+unavailable|"
        r"\boverload(?:ed)?\b|\btemporarily unavailable\b|\bservice unavailable\b|"
        r"\b(?:service|server|backend)\b[^.\n]{0,40}\b(?:unavailable|down|busy|error)\b)",
        re.I)
    # Content/policy/region problems are not transient even if the reply also says "try again".
    _SERVICE_BUSY_EXCLUDE_RE = re.compile(
        r"country|region|policy|safety|not allowed|"
        r"credits?\b|quota|limit reached",
        re.I)

    # Account-level weekly/media/rate-limit signals (English & localized).
    _MEDIA_QUOTA_RE = re.compile(
        r"out of credits|token limit|quota exceeded|"
        r"reached (?:your |the )?(?:weekly |daily |hourly |free |usage |video |image |generation )?limit|"
        r"(?:weekly|free|usage|video|image|generation) limit(?:s)?\s*(?:reached|exceeded|hit|exhausted)|"
        r"limit reached|rate limit(?:ed)?|too many (?:videos|images|requests|generations)|"
        r"haftalık limit|kullanım limiti|limitine ulaşt|kota doldu|kotanız doldu",
        re.I)

    @classmethod
    def _media_quota_exhausted(cls, text: str) -> bool:
        """True when Muse reports that this account hit a weekly, media, or rate-limit cap."""
        clean = cls._clean_model_text(text, limit=2000)
        return bool(clean and cls._MEDIA_QUOTA_RE.search(clean))

    @classmethod
    def _media_service_busy(cls, text: str) -> bool:
        """True only when the reply blames a temporary outage of Muse's media service."""
        clean = cls._clean_model_text(text, limit=2000)
        if not clean or cls._SERVICE_BUSY_EXCLUDE_RE.search(clean):
            return False
        return bool(cls._SERVICE_BUSY_RE.search(clean))

    @classmethod
    def _media_refusal_text(cls, text: str, expect: str) -> str:
        """Return only an explicit media refusal line, never an arbitrary page tail."""
        if not text:
            return ""
        patterns = [
            r"video\s+generation[^\n]{0,160}(?:country|region)[^\n]{0,160}(?:not available|unavailable|not supported)",
            r"^(?:could not|couldn't|cannot|can't|unable to)[^\n]{0,120}video[^\n]{0,160}"
            r"(?:country|region|not available|unavailable|not supported)",
        ] if expect == "video" else [
            r"^(?:image\s+generation\s+failed|unable\s+to\s+generate\s+image)",
            r"^(?:could not|couldn't|cannot|can't|unable to)[^\n]{0,120}image",
        ]
        for line in reversed((text or "").splitlines()):
            clean = cls._clean_model_text(line)
            if clean and any(re.search(pattern, clean, re.I) for pattern in patterns):
                return clean
        return ""

    # ---------------- ----------------
    _EXTRACT_JS = r"""
    (async function(src, expect){
      try{
        var u = src;
        if(!u) return JSON.stringify({ok:false,err:'no-media-src'});
        var r = await fetch(u);
        if(!r.ok) return JSON.stringify({ok:false,err:'media-http-'+r.status});
        var b = await r.blob();
        var ab = await b.arrayBuffer();
        var bytes = new Uint8Array(ab);
        var s = '';
        for(var i=0; i<bytes.length; i+=65536){
          s += String.fromCharCode.apply(null, bytes.subarray(i, i+65536));
        }
        return JSON.stringify({ok:true, mime:b.type||'', size:b.size, url:u, b64:btoa(s)});
      }catch(e){
        return JSON.stringify({ok:false, err:String(e)});
      }
    })(%s, %s)
    """

    # ---------------- / ----------------
    _AGENT_TEXT_JS = (
        "(function(){"
        "var bs=[].slice.call(document.querySelectorAll("
        "'div[class*=\"hatch-chat-groupable-bubble\"]'));"
        "for(var i=bs.length-1;i>=0;i--){"
        "var cs=bs[i].className||'';"
        "if(/hatch-agent-bubble-bg/.test(cs))return bs[i].innerText||'';}"
        "return '';})()"
    )
    _USER_COUNT_JS = (
        "(function(){"
        "var bs=[].slice.call(document.querySelectorAll("
        "'div[class*=\"hatch-chat-groupable-bubble\"]'));"
        "var n=0;for(var i=0;i<bs.length;i++){"
        "if(/chat-user-bubble/.test(bs[i].className||''))n++;}"
        "return String(n);})()"
    )
    _AGENT_COUNT_JS = (
        "(function(){"
        "var bs=[].slice.call(document.querySelectorAll("
        "'div[class*=\"hatch-chat-groupable-bubble\"]'));"
        "var n=0;for(var i=0;i<bs.length;i++){"
        "if(/hatch-agent-bubble-bg/.test(bs[i].className||''))n++;}"
        "return String(n);})()"
    )
    _POLL_CHAT_JS = (
        "(function(){"
        "var els=[...document.querySelectorAll('*')].filter(function(e){"
        "var s=getComputedStyle(e);"
        "return (s.overflowY==='auto'||s.overflowY==='scroll')&&e.scrollHeight>e.clientHeight+100;});"
        "els.sort(function(a,b){return b.scrollHeight-a.scrollHeight;});"
        "if(els[0])els[0].scrollTop=els[0].scrollHeight;"
        "var scope=document.querySelector('main,[class*=\"chat-scroll\"],[class*=\"hatch-chat-scroll\"]')||document.body;"
        "var bs=[].slice.call(scope.querySelectorAll('div[class*=\"hatch-chat-groupable-bubble\"]'))"
        ".filter(function(b){return /hatch-agent-bubble-bg/.test(b.className||'');});"
        "var stop=!!(document.querySelector('[data-testid=\"hatch-composer-stop-button\"]')"
        "||document.querySelector('button[aria-label*=\"Stop\" i]')"
        ");"
        "function extractClean(b,isStreaming){"
        "if(!b)return '';"
        "var pres=b.querySelectorAll('pre');"
        "if(!pres.length)return (b.innerText||'').trim();"
        "var clone=b.cloneNode(true);"
        "var cpres=clone.querySelectorAll('pre');"
        "for(var i=0;i<cpres.length;i++){"
        "var pre=cpres[i];"
        "var code=pre.querySelector('code');"
        "var rawCode=code?code.textContent:pre.textContent;"
        "var lang='';"
        "if(code&&code.className){var lm=code.className.match(/language-([a-z0-9_+-]+)/i);if(lm)lang=lm[1];}"
        "var prev=pre.previousElementSibling;"
        "if(prev&&/copy|copied/i.test(prev.innerText||'')&&(prev.innerText||'').length<40){prev.remove();}"
        "var btns=pre.querySelectorAll('button');for(var j=0;j<btns.length;j++){btns[j].remove();}"
        "var isLastOpen=isStreaming&&(i===cpres.length-1);"
        "var body=(rawCode||'').replace(/^\\n+/,'');"
        "if(!isLastOpen)body=body.replace(/\\n+$/,'');"
        "var fenced='\\n```'+lang+'\\n'+body+(isLastOpen?'':'\\n```\\n');"
        "var rep=document.createTextNode(fenced);"
        "pre.parentNode.replaceChild(rep,pre);}"
        "return (clone.innerText||clone.textContent||'').trim();}"
        "var nonEmpty=bs.filter(function(b){return ((b.innerText||'').trim().length)>0;});"
        "var txt=nonEmpty.length?extractClean(nonEmpty[nonEmpty.length-1],stop):'';"
        "var stage='';"
        "var aside=document.querySelector('aside,[class*=\"right-panel\"],[class*=\"sidebar\"]');"
        "if(aside){var lines=(aside.innerText||'').split('\\n').map(function(x){return x.trim();}).filter(Boolean);"
        "var mi=lines.indexOf('Muse');if(mi>=0&&lines[mi+1]&&lines[mi+1].length<60)stage=lines[mi+1];}"
        "return JSON.stringify({cnt:nonEmpty.length,total:bs.length,txt:txt,stop:stop,stage:stage});})()"
    )

    def _agent_text(self) -> str:
        """Internal helper."""
        try:
            return (self.page.js(self._AGENT_TEXT_JS) or "").strip()
        except Exception:  # noqa: BLE001
            return ""

    def _agent_count(self) -> int:
        try:
            return int(self.page.js(self._AGENT_COUNT_JS) or 0)
        except Exception:  # noqa: BLE001
            return 0

    def _user_count(self) -> int:
        try:
            return int(self.page.js(self._USER_COUNT_JS) or 0)
        except Exception:  # noqa: BLE001
            return 0

    def _poll_chat(self) -> tuple[int, str, bool]:
        try:
            raw = self.page.js(self._POLL_CHAT_JS)
            if raw:
                d = json.loads(raw)
                self._last_chat_stage = (d.get("stage") or "").strip()
                self._last_chat_working = bool(d.get("stop"))
                return int(d.get("cnt") or 0), (d.get("txt") or "").strip(), bool(d.get("stop"))
        except Exception:
            pass
        return 0, "", False

    def _download_chat_files(self, dest_dir: str, timeout: float = 45.0) -> list[dict]:
        """Click downloadable file cards produced by the agent in the current chat and move them to dest_dir."""
        os.makedirs(dest_dir, exist_ok=True)
        dl_dir = self.download_dir
        os.makedirs(dl_dir, exist_ok=True)

        def _snap_dir(d: str) -> set[str]:
            try:
                return {f for f in os.listdir(d) if not f.endswith(".crdownload") and not f.endswith(".tmp")}
            except OSError:
                return set()

        def _unique_dest(directory: str, filename: str) -> str:
            base = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", os.path.basename(filename)).strip() or "file.bin"
            stem, ext = os.path.splitext(base)
            cand = os.path.join(directory, base)
            n = 2
            while os.path.exists(cand):
                cand = os.path.join(directory, f"{stem}_{n}{ext}")
                n += 1
            return cand

        def _wait_stable(path: str, wait_s: float = 15.0) -> bool:
            end = time.monotonic() + wait_s
            prev = -1
            while time.monotonic() < end:
                if not os.path.exists(path):
                    return False
                try:
                    sz = os.path.getsize(path)
                except OSError:
                    time.sleep(0.2)
                    continue
                if sz > 0 and sz == prev:
                    return True
                prev = sz
                time.sleep(0.3)
            return os.path.exists(path) and os.path.getsize(path) > 0

        # 1. Direct <a download> links or visible Download buttons
        find_js = r"""(function(){
            var sels = [];
            var seen = new Set();
            function ok(el){
                if(!el || seen.has(el)) return false;
                if(el.closest('form, [class*="chat-user-bubble"], [data-testid="app-download-dock-mark"], [data-testid="hatch-chat-switcher-trigger"]')) return false;
                var r = el.getBoundingClientRect();
                if(r.width === 0 || r.height === 0) return false;
                seen.add(el);
                return true;
            }
            document.querySelectorAll('a[download]').forEach(function(a){
                if(ok(a)) sels.push(a);
            });
            document.querySelectorAll('button, [role="button"], [role="menuitem"]').forEach(function(b){
                var al = (b.getAttribute('aria-label') || '').trim();
                var tx = (b.innerText || '').trim();
                if(/^(download|indir)$/i.test(al) || /^download\b/i.test(al) || /^(download|indir)$/i.test(tx)){
                    if(ok(b)) sels.push(b);
                }
            });
            window.__m2a_dl_btns = sels;
            return sels.length;
        })()"""

        # 2. Muse workspace file cards: [data-testid^="hatch-chat-file-card-"]
        find_cards_js = r"""(function(){
            var cards = [];
            var seen = new Set();
            document.querySelectorAll('[data-testid^="hatch-chat-file-card-"]').forEach(function(el){
                if(el.closest('[class*="chat-user-bubble"], form')) return;
                var tid = el.getAttribute('data-testid') || '';
                if(seen.has(tid)) return;
                var r = el.getBoundingClientRect();
                if(r.width === 0 || r.height === 0) return;
                seen.add(tid);
                cards.push(el);
            });
            window.__m2a_file_cards = cards;
            return cards.length;
        })()"""

        click_modal_dl_js = r"""(function(){
            var cands = Array.from(document.querySelectorAll('button, a, [role="button"], [role="menuitem"]'));
            for(var i = cands.length - 1; i >= 0; i--){
                var el = cands[i];
                if(el.closest('form, [class*="chat-user-bubble"], [data-testid="app-download-dock-mark"]')) continue;
                var r = el.getBoundingClientRect();
                if(r.width === 0 || r.height === 0) continue;
                var al = (el.getAttribute('aria-label') || '').trim();
                var tx = (el.innerText || '').trim();
                if(el.hasAttribute('download') || /^(download|indir)$/i.test(al) || /^download\b/i.test(al) || /^(download|indir)$/i.test(tx)){
                    el.click();
                    return 'clicked:' + (al || tx || 'a-download');
                }
            }
            return 'no-dl-btn';
        })()"""

        close_modal_js = r"""(function(){
            document.dispatchEvent(new KeyboardEvent('keydown', {key:'Escape', code:'Escape', keyCode:27, bubbles:true}));
            var closeBtn = Array.from(document.querySelectorAll('[role="dialog"] button, aside button')).find(function(b){
                var al = (b.getAttribute('aria-label') || '').trim();
                return /^(close|kapat)$/i.test(al);
            });
            if(closeBtn) closeBtn.click();
        })()"""

        def _collect_new(step_before: set[str], wait_s: float):
            step_deadline = time.monotonic() + wait_s
            new_files: set[str] = set()
            while time.monotonic() < step_deadline:
                try:
                    entries = os.listdir(dl_dir)
                except OSError:
                    entries = []
                in_flight = any(f.endswith(".crdownload") or f.endswith(".tmp") for f in entries)
                now_files = {f for f in entries if not f.endswith(".crdownload") and not f.endswith(".tmp")}
                diff = now_files - step_before
                if diff and not in_flight:
                    new_files = diff
                    break
                time.sleep(0.35)
            for fname in sorted(new_files):
                src_path = os.path.join(dl_dir, fname)
                if not _wait_stable(src_path):
                    continue
                try:
                    h = hashlib.sha256()
                    with open(src_path, "rb") as fh:
                        for blk in iter(lambda: fh.read(65536), b""):
                            h.update(blk)
                    digest = h.hexdigest()
                except OSError:
                    continue
                if digest in seen_hashes:
                    continue
                seen_hashes.add(digest)
                dst_path = _unique_dest(dest_dir, fname)
                moved = False
                for _ in range(3):
                    try:
                        shutil.move(src_path, dst_path)
                        moved = True
                        break
                    except OSError:
                        time.sleep(0.35)
                if not moved:
                    try:
                        shutil.copy2(src_path, dst_path)
                        moved = True
                    except OSError:
                        continue
                if moved and os.path.exists(dst_path):
                    results.append({
                        "path": dst_path,
                        "name": os.path.basename(dst_path),
                        "size_bytes": os.path.getsize(dst_path),
                    })

        try:
            btn_count = int(self.page.js(find_js) or 0)
        except Exception:
            btn_count = 0
        try:
            card_count = int(self.page.js(find_cards_js) or 0)
        except Exception:
            card_count = 0

        results: list[dict] = []
        seen_hashes: set[str] = set()
        before = _snap_dir(dl_dir)

        for idx in range(min(btn_count, 10)):
            step_before = _snap_dir(dl_dir)
            try:
                self.page.js(f"(function(){{ var b = (window.__m2a_dl_btns || [])[{idx}]; if(b){{ b.scrollIntoView({{block:'center'}}); b.click(); }} }})()")
            except Exception:
                continue
            _collect_new(step_before, min(timeout, 20.0))
            if idx + 1 < btn_count:
                time.sleep(0.4)

        for idx in range(min(card_count, 10)):
            step_before = _snap_dir(dl_dir)
            try:
                self.page.js(f"""(function(){{
                    var c = (window.__m2a_file_cards || [])[{idx}];
                    if(c){{
                        c.scrollIntoView({{block:'center'}});
                        try{{c.dispatchEvent(new PointerEvent('pointerdown',{{bubbles:true}}));}}catch(e){{}}
                        try{{c.dispatchEvent(new MouseEvent('mousedown',{{bubbles:true}}));}}catch(e){{}}
                        try{{c.dispatchEvent(new MouseEvent('mouseup',{{bubbles:true}}));}}catch(e){{}}
                        c.click();
                    }}
                }})()""")
            except Exception:
                continue
            time.sleep(1.5)
            try:
                st = self.page.js(click_modal_dl_js)
                if st == "no-dl-btn":
                    time.sleep(1.0)
                    st = self.page.js(click_modal_dl_js)
            except Exception as exc:
                st = f"err:{exc}"
            log.info("[Download Card]card_count=%d idx=%d st=%s dl_dir=%s", card_count, idx, st, dl_dir)
            if isinstance(st, str) and st.startswith("clicked:"):
                _collect_new(step_before, min(timeout, 25.0))
            elif st == "no-dl-btn":
                try:
                    mbtns = self.page.js(r"""(function(){
                        return JSON.stringify(Array.from(document.querySelectorAll('[role="dialog"] button, [role="dialog"] a, [data-radix-popper-content-wrapper] button, aside button')).slice(0, 20).map(function(b){
                            return {tag:b.tagName, tid:b.getAttribute('data-testid')||'', aria:b.getAttribute('aria-label')||'', txt:(b.innerText||'').trim().slice(0,50)};
                        }));
                    })()""")
                    log.info("[Download Card Modal Btns]%s", str(mbtns)[:1200])
                except Exception:
                    pass
            try:
                self.page.js(close_modal_js)
            except Exception:
                pass
            time.sleep(0.4)

        # Catch any stray file downloaded automatically during the turn
        stray = _snap_dir(dl_dir) - before
        for fname in sorted(stray):
            src_path = os.path.join(dl_dir, fname)
            if not _wait_stable(src_path, wait_s=5.0):
                continue
            try:
                h = hashlib.sha256()
                with open(src_path, "rb") as fh:
                    for blk in iter(lambda: fh.read(65536), b""):
                        h.update(blk)
                digest = h.hexdigest()
            except OSError:
                continue
            if digest in seen_hashes:
                continue
            seen_hashes.add(digest)
            dst_path = _unique_dest(dest_dir, fname)
            try:
                shutil.move(src_path, dst_path)
                results.append({
                    "path": dst_path,
                    "name": os.path.basename(dst_path),
                    "size_bytes": os.path.getsize(dst_path),
                })
            except OSError:
                pass

        return results

    def chat_stream(self, cookies: dict, prompt: str, expires: dict | None = None,
                    timeout: int | None = None, account_id: str | None = None,
                    stop_event=None, reference_images: list[str] | None = None,
                    download_dir: str | None = None, downloaded_out: list | None = None,
                    allow_text: bool = False):
        """Internal helper."""
        timeout = int(timeout or getattr(self.cfg, "chat_timeout", 300))
        self._last_chat_stage = ""
        self._last_chat_working = False
        self.ensure_page(cookies, expires, account_id=account_id)
        # Upload veya download istendiğinde eski sohbet dosyalarının karışmaması için temiz sekme aç.
        need_clean_thread = bool(reference_images or download_dir)
        self.reset_thread(for_chat=not need_clean_thread)
        upload = None
        if reference_images:
            self._dismiss_popups()
            time.sleep(1.2)
            upload = self._attach_images(reference_images, allow_text=allow_text)
        try:
            base_agent, base_text, _ = self._poll_chat()
            sent_st = self._send(prompt)
            if sent_st not in ("clicked", "enter-sent"):
                self._dismiss_popups()
                time.sleep(1.5)
                sent_st = self._send(prompt)
            if sent_st not in ("clicked", "enter-sent"):
                raise MuseGenerationError(f"Prompt send not confirmed ({sent_st})")

            t_sent = time.time()
            deadline = t_sent + timeout
            idle_first_deadline = min(deadline, t_sent + (120.0 if download_dir else 45.0))
            sent, last, stable = "", None, 0
            got_first = False
            ever_saw_stop = False
            stop_gone_since: float | None = None

            # 1. Stop / 40s
            while time.time() < deadline:
                if stop_event is not None and stop_event.is_set():
                    return
                time.sleep(0.06)
                cnt, cur, has_stop = self._poll_chat()
                if has_stop:
                    ever_saw_stop = True
                    stop_gone_since = None
                elif ever_saw_stop and stop_gone_since is None:
                    stop_gone_since = time.time()

                if not cur or (cnt <= base_agent and cur == base_text):
                    now = time.time()
                    if now - t_sent > 14.0:
                        try:
                            tail = self.page.js("document.body.innerText.slice(-500)") or ""
                        except Exception:
                            tail = ""
                        if "Still sending" in tail or "Connecting..." in tail:
                            raise MuseGenerationError("Cloud VM connection timed out (Still sending)")
                    # Stop 45stimeout
                    if not has_stop and not ever_saw_stop and now >= idle_first_deadline:
                        break
                    # Stop 10s
                    if not has_stop and stop_gone_since is not None and (now - stop_gone_since) >= 10.0:
                        break
                    continue

                delta = cur[len(sent):] if cur.startswith(sent) else cur
                if delta:
                    # Muse gecici yogunluk / backend hatasini ("Sorry, I can't help you with this request right now...")
                    # hic yield etmeden yakala ki app.py baska hesapla otomatik retry yapabilsin.
                    if re.search(r"^(?:sorry|i['’]m sorry|something went wrong)", cur.strip(), re.I) and len(cur) < 180:
                        time.sleep(0.5)
                        _, cur2, has_stop2 = self._poll_chat()
                        check_txt = (cur2 or cur).strip()
                        if len(check_txt) < 200 and re.search(
                            r"(?:can['’]t help you with this request right now|something went wrong|try again later)",
                            check_txt, re.I,
                        ):
                            raise MuseGenerationError(f"Muse gecici yogunluk yaniti — otomatik retry: {check_txt[:100]}")
                        cur = cur2 or cur
                        delta = cur[len(sent):] if cur.startswith(sent) else cur
                    sent = cur
                    yield delta
                    last = cur
                    got_first = True
                    break

            if not got_first and not download_dir:
                raise MuseGenerationError("Timed out waiting for first token from assistant")

            # 2. DOM yield
            def _safe_delta(prev_sent: str, new_cur: str) -> str:
                if not prev_sent:
                    return new_cur
                if new_cur.startswith(prev_sent):
                    return new_cur[len(prev_sent):]
                
                core = prev_sent.rstrip("`\r\n ")
                if core and new_cur.startswith(core):
                    tail_new = new_cur[len(core):]
                    tail_old = prev_sent[len(core):]
                    if tail_new.startswith(tail_old):
                        return tail_new[len(tail_old):]
                    return tail_new if len(tail_new) > len(tail_old) else ""
                
                return ""

            no_stop_since: float | None = None
            prev_cnt = base_agent
            completed_normally = False
            while time.time() < deadline:
                if stop_event is not None and stop_event.is_set():
                    return
                time.sleep(0.06)
                cnt, cur, has_stop = self._poll_chat()
                if not has_stop:
                    if no_stop_since is None:
                        no_stop_since = time.time()
                else:
                    no_stop_since = None
                if not cur:
                    if not has_stop and no_stop_since is not None and (time.time() - no_stop_since) >= 2.0:
                        completed_normally = True
                        break
                    continue

                # Yeni bir agent baloncuğu geldiyse (ör. dosya üretimi sonrası final mesajı) sıfırla
                if download_dir and cnt > prev_cnt and prev_cnt > base_agent and cur != last:
                    prev_cnt = cnt
                    sent = cur
                    yield "\n\n" + cur
                    last, stable = cur, 0
                    continue
                if cnt > prev_cnt:
                    prev_cnt = cnt

                if cur != last:
                    delta = _safe_delta(sent, cur)
                    if delta:
                        sent = sent + delta
                        yield delta
                        last, stable = cur, 0
                        continue
                    last = cur
                stable += 1
                # download_dir modunda sağ panel hâlâ Working ise erken çıkma
                still_working = bool(download_dir and self._last_chat_working)
                # Stop 22 1.3s
                if not has_stop and not still_working and stable >= 22:
                    completed_normally = True
                    break
                # Stop 3.5s
                if not has_stop and not still_working and no_stop_since is not None and (time.time() - no_stop_since) >= 3.5:
                    completed_normally = True
                    break
                # Stop // 60sdownload_dir deadline'a kadar
                if has_stop and not download_dir and stable >= 1000:
                    completed_normally = True
                    break

            self._last_chat_working = False
            self._last_chat_stage = ""
            if not completed_normally and time.time() >= deadline:
                raise MuseGenerationError("Timed out waiting for assistant reply")

            if download_dir and downloaded_out is not None:
                time.sleep(0.8)
                try:
                    dl_files = self._download_chat_files(download_dir)
                    downloaded_out.extend(dl_files)
                except Exception as exc:
                    log.warning("Sohbet dosya indirme hatasi: %s", exc)
        finally:
            if upload and upload.get("dir"):
                shutil.rmtree(upload["dir"], ignore_errors=True)

    def chat(self, cookies: dict, prompt: str, expires: dict | None = None,
             timeout: int | None = None, account_id: str | None = None) -> str:
        """Internal helper."""
        out = ""
        for chunk in self.chat_stream(cookies, prompt, expires, timeout, account_id=account_id):
            out += chunk
        return out

    def extract_bytes(self, src: str, expect: str = "image", retries: int = 4):
        last = "unknown"
        for _ in range(retries):
            raw = self.page.js(self._EXTRACT_JS % (json.dumps(src), json.dumps(expect)),
                               await_promise=True, timeout=600)
            try:
                info = json.loads(raw) if isinstance(raw, str) else raw
            except Exception:  # noqa: BLE001
                info = {"ok": False, "err": f"parse failed {str(raw)[:150]}"}
            if info.get("ok"):
                return base64.b64decode(info["b64"]), info.get("mime", ""), info.get("url", "")
            last = info.get("err", "unknown")
            time.sleep(2)
        raise MuseGenerationError(f"Failed to retrieve generated output: {last}")

    # ---------------- #62----------------
    # muse.ai 2026-11-19 498px blob:usage=thumbnail
    
    # < 1000
    _OPEN_VIEWER_JS = r"""(function(src){
      var img=[...document.querySelectorAll('img')].find(function(m){return (m.currentSrc||m.src||'')===src;});
      if(!img) return 'no-thumbnail';
      var box=img.closest('[data-testid^="hatch-chat-attachment-presentation-"]');
      var b=img.closest('button,[role=button]');
      if(!b||!box||!box.contains(b)) return 'no-button';
      if(b.disabled||b.getAttribute('aria-disabled')==='true') return 'disabled';
      b.click(); return 'clicked';
    })(%s)"""
    _VIEWER_IMG_JS = r"""(function(src, minW){
      var best=null;
      document.querySelectorAll('img').forEach(function(m){
        var s=m.currentSrc||m.src||'';
        if(!s||s===src||!m.complete||!(m.naturalWidth>minW)) return;
        if(m.closest('[data-testid^="hatch-chat-attachment-presentation-"]')) return;
        var area=m.naturalWidth*m.naturalHeight;
        if(!best||area>best.area) best={src:s,w:m.naturalWidth,h:m.naturalHeight,area:area,
          dialog:!!m.closest('[role=dialog],[aria-modal=true]')};
      });
      return JSON.stringify(best);
    })(%s, %s)"""
    _CLOSE_VIEWER_JS = (
        "(function(){var t=document.activeElement||document.body;"
        "['keydown','keyup'].forEach(function(k){t.dispatchEvent(new KeyboardEvent(k,"
        "{key:'Escape',code:'Escape',keyCode:27,which:27,bubbles:true,cancelable:true}));});return 1;})()"
    )

    def _full_image_src(self, att: dict, timeout: float = 20.0) -> dict | None:
        """{src, w, h} of the full-size picture behind a chat thumbnail, or None (keep the thumbnail)."""
        src = att.get("src") or ""
        w, h = int(att.get("w") or 0), int(att.get("h") or 0)
        if not src or not w or max(w, h) >= 1000:
            return None
        try:
            opened = self.page.js(self._OPEN_VIEWER_JS % json.dumps(src))
        except Exception as exc:  # noqa: BLE001
            opened = "error: %s" % type(exc).__name__
        if opened != "clicked":
            log.warning("Only %sx%s thumbnail available (viewer failed: %s); returning thumbnail", w, h, opened)
            return None
        best, stable = None, 0
        deadline = time.time() + timeout
        while time.time() < deadline:
            time.sleep(0.5)
            try:
                raw = self.page.js(self._VIEWER_IMG_JS % (json.dumps(src), w))
                cur = json.loads(raw) if raw else None
            except Exception:  # noqa: BLE001
                cur = None
            if not cur:
                continue
            if best and cur["src"] == best["src"]:
                stable += 1
            else:
                best, stable = cur, 0
            if stable >= 2:     # the same larger picture for about a second: fully loaded
                break
        if not best:
            log.warning("Viewer showed no image larger than %sx%s; returning thumbnail", w, h)
        return best

    _OPEN_VIDEO_VIEWER_JS = r"""(function(src){
      var el = [...document.querySelectorAll('img,video')].find(function(m){return (m.currentSrc||m.src||'')===src;});
      var box = el ? el.closest('[data-testid^="hatch-chat-attachment-presentation-"]') : null;
      if(!box){
        var boxes = [...document.querySelectorAll('[data-testid="hatch-chat-attachment-presentation-video"]')];
        box = boxes.length ? boxes[boxes.length - 1] : null;
      }
      if(!box) return 'no-video-box';
      var b = box.querySelector('button,[role=button]') || box.closest('button,[role=button]');
      if(!b) return 'no-button';
      if(b.disabled || b.getAttribute('aria-disabled')==='true') return 'disabled';
      b.click();
      return 'clicked';
    })(%s)"""
    _VIEWER_VIDEO_JS = r"""(function(){
      var best = null;
      document.querySelectorAll('video').forEach(function(v){
        if(v.closest('[data-testid^="hatch-chat-attachment-presentation-"]')) return;
        var inDlg = !!v.closest('[role=dialog],[aria-modal=true]');
        var s = v.currentSrc || v.src || '';
        if(!s){
          var so = v.querySelector('source');
          if(so) s = so.src || '';
        }
        if(!s) return;
        var w = v.videoWidth || 0, h = v.videoHeight || 0;
        var score = (inDlg ? 10000000 : 0) + (w * h);
        if(!best || score > best.score){
          best = {src: s, w: w, h: h, dur: Number.isFinite(v.duration) ? v.duration : 0, inDialog: inDlg, score: score};
        }
      });
      return JSON.stringify(best);
    })()"""
    _VIEWER_OPEN_MENU_JS = r"""(function(){
      var dlg = document.querySelector('[role=dialog],[aria-modal=true]') || document.body;
      var btns = [...dlg.querySelectorAll('button,[role=button]')].filter(function(b){
        var r = b.getBoundingClientRect();
        return r.width > 12 && r.height > 12 && r.top < 140 && r.left > window.innerWidth * 0.5;
      });
      var more = btns.find(function(b){
        var a = (b.getAttribute('aria-label') || b.getAttribute('title') || b.innerText || '').toLowerCase();
        return b.getAttribute('aria-haspopup') === 'menu' || /more|option|menu|action|\.\.\.|…/.test(a);
      });
      if(!more && btns.length){
        btns.sort(function(a,b){ return b.getBoundingClientRect().right - a.getBoundingClientRect().right; });
        more = btns[0];
      }
      if(!more) return 'no-more-btn';
      more.click();
      return 'clicked-more';
    })()"""
    _VIEWER_CLICK_SAVE_JS = r"""(function(){
      var items = [...document.querySelectorAll('[role=menuitem],button,a')];
      var save = items.find(function(el){
        var r = el.getBoundingClientRect();
        if(r.width < 10 || r.height < 10) return false;
        var t = (el.innerText || el.getAttribute('aria-label') || '').trim().toLowerCase();
        return t === 'save' || t === 'download' || t.startsWith('save ') || t.startsWith('download ');
      });
      if(!save) return 'no-save-btn';
      save.click();
      return 'clicked-save';
    })()"""

    def _full_video_src(self, att: dict, timeout: float = 25.0) -> dict | None:
        """Click a chat video thumbnail card to open the lightbox viewer and return {src, w, h, dur}."""
        src = att.get("src") or ""
        try:
            opened = self.page.js(self._OPEN_VIDEO_VIEWER_JS % json.dumps(src))
        except Exception as exc:  # noqa: BLE001
            opened = f"error: {type(exc).__name__}"
        if opened != "clicked":
            log.warning("Video viewer open failed (%s)", opened)
            return None
        best = None
        deadline = time.time() + timeout
        while time.time() < deadline:
            time.sleep(0.6)
            try:
                raw = self.page.js(self._VIEWER_VIDEO_JS)
                cur = json.loads(raw) if raw else None
            except Exception:  # noqa: BLE001
                cur = None
            if cur and cur.get("inDialog") and cur.get("src"):
                best = cur
                if (cur.get("w") or 0) > 0:
                    return best
        return best

    def _download_from_viewer(self, timeout: int = 120) -> str | None:
        """While the lightbox viewer is open, click the top-right '...' menu -> 'Save' and wait for file."""
        directory = self.download_dir
        before = set(os.listdir(directory))
        try:
            m = self.page.js(self._VIEWER_OPEN_MENU_JS)
            if m != "clicked-more":
                log.warning("Viewer '...' menu click failed: %s", m)
                return None
            time.sleep(0.6)
            s = self.page.js(self._VIEWER_CLICK_SAVE_JS)
            if s != "clicked-save":
                log.warning("Viewer 'Save' button click failed: %s", s)
                return None
        except Exception as exc:  # noqa: BLE001
            log.warning("Viewer menu/save click error: %s", exc)
            return None
        deadline = time.time() + timeout
        while time.time() < deadline:
            time.sleep(0.5)
            new = [f for f in set(os.listdir(directory)) - before if not f.endswith(".crdownload")]
            if new:
                p = os.path.join(directory, new[0])
                sz = -1
                for _ in range(10):
                    cur = os.path.getsize(p)
                    if cur > 0 and cur == sz:
                        return p
                    sz = cur
                    time.sleep(0.3)
                return p
        return None

    def _close_viewer(self):
        try:
            self.page.js(self._CLOSE_VIEWER_JS)
        except Exception:  # noqa: BLE001
            pass

    # ---------------- ----------------
    def _download_fallback(self, src: str, timeout: int = 180) -> str | None:
        directory = self.download_dir
        before = set(os.listdir(directory))
        # ponytail: fail closed when the selected result has no local download;
        # never click an unrelated/global button that can return the upload.
        clicked = self.page.js("""(function(src){
            var media=[...document.querySelectorAll('img,video')]
                .find(m=>(m.currentSrc||m.src||'')===src);
            var node=media && media.closest('[data-testid^="hatch-chat-attachment-presentation-"]');
            if(!node) return 'none';
            node=node.closest('[class*="group/widget-presentation"]')||node;
            var b=[...node.querySelectorAll('button,[role=button]')]
                .find(x=>/download/i.test(x.getAttribute('aria-label')||''));
            if(!b) return 'none';
            b.click();return 'ok';
        })(%s)""" % json.dumps(src))
        if clicked == "none":
            return None
        deadline = time.time() + timeout
        while time.time() < deadline:
            time.sleep(1.5)
            new = [f for f in (set(os.listdir(directory)) - before)
                   if not f.endswith(".crdownload")]
            if new:
                p = os.path.join(directory, max(
                    new, key=lambda f: os.path.getmtime(os.path.join(directory, f))))
                if os.path.getsize(p) > 0:
                    return p
        return None

    def _normalize_image(self, img: str) -> tuple[str, str]:
        """Normalize one reference file (image/video/audio/document) and enforce
        source, MIME, size and video-duration policy."""
        if not img:
            return "", "image/png"
        img = str(img).strip()

        def checked(data: bytes, mime: str, fallback: str = "image/png",
                    name: str = "") -> tuple[str, str]:
            mime = (mime or "").split(";", 1)[0].strip().lower()
            mime = _MIME_ALIASES.get(mime, mime)
            if mime in _GENERIC_MIMES:
                mime = (_sniff_mime(data)
                        or _MIME_ALIASES.get(mimetypes.guess_type(name)[0] or "",
                                             mimetypes.guess_type(name)[0] or "")
                        or "")
            if mime not in REFERENCE_MIME_EXT:
                raise MuseGenerationError(
                    f"Unsupported reference file type ({mime or 'unknown'}); "
                    "Supported: images, video (mp4/mov/webm/3gp), audio (mp3/wav/m4a/ogg/flac/aac/opus), and PDF/Word")
            if len(data) > MAX_REFERENCE_IMAGE_BYTES:
                raise MuseGenerationError(
                    f"Single reference file exceeds {MAX_REFERENCE_IMAGE_BYTES // _MIB} MiB limit")
            if mime.startswith("video/"):
                seconds = _webm_duration(data) if mime == "video/webm" else _mp4_duration(data)
                if seconds is None or not math.isfinite(seconds) or seconds <= 0:
                    raise MuseGenerationError("Could not determine reference video duration; provide a valid MP4/MOV/WebM/3GP file")
                if seconds > MAX_REFERENCE_VIDEO_SECONDS:
                    raise MuseGenerationError(
                        f"Reference video duration {seconds:.0f}s exceeds {MAX_REFERENCE_VIDEO_SECONDS} seconds limit")
            return base64.b64encode(data).decode("ascii"), mime

        if img.startswith("data:"):
            head, sep, payload = img.partition(",")
            if not sep:
                raise MuseGenerationError("Invalid reference Data URL format")
            mime = head[5:].split(";", 1)[0]
            try:
                data = (base64.b64decode(payload.strip(), validate=True)
                        if ";base64" in head.lower()
                        else urllib.parse.unquote_to_bytes(payload))
            except (binascii.Error, ValueError) as exc:
                raise MuseGenerationError("Invalid reference Data URL encoding") from exc
            return checked(data, mime)

        if img.startswith(("http://", "https://")):
            try:
                req = urllib.request.Request(img, headers={"User-Agent": "Mozilla/5.0"})
                response = (urllib.request.urlopen(req, timeout=20)
                            if self.cfg.ref_image_private_fetch
                            else _open_public_ref_image(img))
                with response as resp:
                    declared = resp.headers.get("Content-Type")
                    mime = resp.headers.get_content_type() if declared else ""
                    data = resp.read(MAX_REFERENCE_IMAGE_BYTES + 1)
                return checked(data, mime, name=urllib.parse.urlsplit(img).path)
            except (RefImageSafetyError, MuseGenerationError):
                raise
            except Exception as exc:
                raise MuseGenerationError(
                    f"Failed to download remote reference: {type(exc).__name__}") from exc

        # Raw Base64 contains no server-side path and remains safe in restricted mode.
        try:
            return checked(base64.b64decode(img, validate=True), "")
        except (binascii.Error, ValueError):
            pass

        if not self.cfg.ref_image_local_files:
            raise RefImageSafetyError(
                "Local reference file path denied; explicitly set "
                "MUSE2API_REF_IMAGE_LOCAL_FILES=1")
        if os.path.isfile(img):
            try:
                if os.path.getsize(img) > MAX_REFERENCE_IMAGE_BYTES:
                    raise MuseGenerationError(
                        f"Single reference file exceeds {MAX_REFERENCE_IMAGE_BYTES // _MIB} MiB limit")
                with open(img, "rb") as f:
                    return checked(f.read(MAX_REFERENCE_IMAGE_BYTES + 1),
                                   mimetypes.guess_type(img)[0] or "", name=img)
            except MuseGenerationError:
                raise
            except Exception as exc:
                raise MuseGenerationError(
                    f"Failed to read local reference file: {type(exc).__name__}") from exc
        raise MuseGenerationError("Reference must be a URL, Data URL, local file path, or valid Base64")

    def _clear_attachments(self):
        """Internal helper."""
        try:
            self.page.js(
                "(function(){"
                "var btns=Array.from(document.querySelectorAll('button[aria-label]')).filter(function(b){"
                "var al=b.getAttribute('aria-label')||'';"
                "return /remove\\s*attachment/i.test(al);"
                "});"
                "btns.forEach(function(b){b.click();});"
                "Array.from(document.querySelectorAll('input[type=\"file\"]')).forEach(function(inp){inp.value='';});"
                "return btns.length;"
                "})()")
            time.sleep(0.3)
        except Exception:
            pass

    # muse hatch-composer-placeholder-overlay <form>
    # textarea Remove attachment
    # overlay / form textarea
    _COMPOSER_ROOTS_JS = """
        function __composerRoots(){
            var ov = document.querySelector('[data-testid="hatch-composer-placeholder-overlay"]');
            var legacy = ov ? (ov.closest('form') || ov.parentElement.parentElement.parentElement) : null;
            if (legacy) return [legacy];
            var ta = document.querySelector('textarea');
            if (!ta) return [];
            var form = ta.closest('form');
            if (form) return [form];
            var out = [], el = ta.parentElement;
            for (var i = 0; i < 4 && el && el !== document.body; i++) { out.push(el); el = el.parentElement; }
            return out;
        }
    """

    _FILE_INPUT_JS = "(function(){" + _COMPOSER_ROOTS_JS + """
        var inputs = Array.from(document.querySelectorAll('input[type="file"]'));
        var roots = __composerRoots();
        for (var r of roots) {
            var hit = inputs.find(function(x){ return r.contains(x); });
            if (hit) return hit;
        }
        return null;
    })()"""

    _ATTACHED_COUNT_JS = "(function(){" + _COMPOSER_ROOTS_JS + """
        var rx = /remove\\s*attachment/i;
        var bubble = '[class*=chat-user-bubble], [class*="group/msg"], [class*=hatch-chat-groupable-bubble]';
        var roots = __composerRoots();
        for (var r of roots) {
            var n = Array.from(r.querySelectorAll('button[aria-label]')).filter(function(b){
                return rx.test(b.getAttribute('aria-label') || '') && !b.closest(bubble);
            }).length;
            if (n) return n;
        }
        return 0;
    })()"""

    def _set_input_files(self, paths: list[str], clear_first: bool = True):
        """Attach files to composer input[type=file], clearing value first so retries always fire React onChange."""
        t_end = time.monotonic() + 8.0
        object_id = None
        while time.monotonic() < t_end:
            res = self.page.send("Runtime.evaluate", {
                "expression": self._FILE_INPUT_JS, "returnByValue": False})
            object_id = (res.get("result", {}).get("result", {}) or {}).get("objectId")
            if object_id:
                break
            time.sleep(0.25)
        if not object_id:
            raise MuseGenerationError("File upload input not found; generation stopped")
        if clear_first:
            try:
                self.page.send("Runtime.callFunctionOn", {
                    "objectId": object_id,
                    "functionDeclaration": "function(){ try { this.value = ''; } catch(e) {} }",
                })
            except Exception:
                pass
        self.page.send("DOM.setFileInputFiles",
                       {"files": paths, "objectId": object_id}, timeout=60)
        try:
            self.page.send("Runtime.callFunctionOn", {
                "objectId": object_id,
                "functionDeclaration": (
                    "function(){ try {"
                    " this.dispatchEvent(new Event('input', {bubbles:true}));"
                    " this.dispatchEvent(new Event('change', {bubbles:true}));"
                    "} catch(e) {} }"
                ),
            })
        except Exception:
            pass

    def _attach_images(self, image_data: list[str], allow_text: bool = False) -> dict | None:
        """Internal helper."""
        if len(image_data) > MAX_REFERENCE_IMAGES:
            raise MuseGenerationError(f"At most {MAX_REFERENCE_IMAGES} reference files allowed")
        # entries: list of (kind, payload_or_path, desired_filename, sha256_or_none)
        entries = []
        total_bytes = 0
        for index, value in enumerate(image_data):
            if not value:
                continue
            # Zero-copy local file fast-path (preserves original filename, avoids 3x base64 RAM spike)
            is_local_path = (
                isinstance(value, str)
                and not value.startswith(("data:", "http://", "https://"))
                and self.cfg.ref_image_local_files
                and os.path.isfile(value)
            )
            if is_local_path:
                fsize = os.path.getsize(value)
                if fsize <= 0:
                    raise MuseGenerationError(f"Reference file #{index + 1} is empty")
                if fsize > MAX_REFERENCE_IMAGE_BYTES:
                    raise MuseGenerationError(
                        f"Single reference file exceeds {MAX_REFERENCE_IMAGE_BYTES // _MIB} MiB limit")
                total_bytes += fsize
                if total_bytes > MAX_REFERENCE_TOTAL_BYTES:
                    raise MuseGenerationError(
                        f"Total reference size exceeds {MAX_REFERENCE_TOTAL_BYTES // _MIB} MiB limit")
                ext = os.path.splitext(value)[1].lower()
                if allow_text and ext in CHAT_TEXT_UPLOAD_EXTS:
                    entries.append(("local", value, os.path.basename(value)))
                    continue
                # Validate binary media/document via existing _normalize_image rules without keeping b64 in RAM
                with open(value, "rb") as fh:
                    head = fh.read(65536)
                sniffed = _sniff_mime(head)
                guessed = mimetypes.guess_type(value)[0] or ""
                mime = sniffed or _MIME_ALIASES.get(guessed.lower(), guessed.lower())
                if mime not in REFERENCE_MIME_EXT:
                    # Fallback to full _normalize_image for strict error consistency
                    b64, mime = self._normalize_image(value)
                    if not b64:
                        raise MuseGenerationError(f"Failed to read reference file #{index + 1}; generation stopped")
                entries.append(("local", value, os.path.basename(value)))
                continue

            b64, mime = self._normalize_image(value)
            if not b64:
                raise MuseGenerationError(f"Failed to read reference file #{index + 1}; generation stopped")
            try:
                data = base64.b64decode(b64, validate=True)
            except (binascii.Error, ValueError) as exc:
                raise MuseGenerationError(f"Invalid encoding for reference file #{index + 1}") from exc
            total_bytes += len(data)
            if total_bytes > MAX_REFERENCE_TOTAL_BYTES:
                raise MuseGenerationError(
                    f"Total reference size exceeds {MAX_REFERENCE_TOTAL_BYTES // _MIB} MiB limit")
            entries.append(("bytes", data, f"reference_{index + 1}{REFERENCE_MIME_EXT.get(mime, '.bin')}"))
        if not entries:
            return None

        self._clear_attachments()
        # Snap Chromium cannot read the host's /tmp; profile_dir is shared with it.
        os.makedirs(self.cfg.profile_dir, exist_ok=True)
        upload_dir = tempfile.mkdtemp(prefix="muse2grid-refs-", dir=self.cfg.profile_dir)
        hashes = set()
        file_paths = []
        used_names: set[str] = set()
        try:
            for kind, payload, raw_name in entries:
                safe_name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", os.path.basename(raw_name)).strip() or "attachment.bin"
                stem, ext = os.path.splitext(safe_name)
                cand_name = safe_name
                n = 2
                while cand_name.lower() in used_names:
                    cand_name = f"{stem}_{n}{ext}"
                    n += 1
                used_names.add(cand_name.lower())
                path = os.path.join(upload_dir, cand_name)
                if kind == "local":
                    try:
                        os.link(payload, path)
                    except OSError:
                        shutil.copy2(payload, path)
                    h = hashlib.sha256()
                    with open(path, "rb") as fh:
                        for blk in iter(lambda: fh.read(65536), b""):
                            h.update(blk)
                    hashes.add(h.hexdigest())
                else:
                    with open(path, "wb") as f:
                        f.write(payload)
                    hashes.add(hashlib.sha256(payload).hexdigest())
                file_paths.append(path)
        except Exception as e:
            shutil.rmtree(upload_dir, ignore_errors=True)
            raise MuseGenerationError("Failed to attach reference file; generation stopped") from e

        try:
            # A remove button proves attachment presence, not upstream processing success.
            # Wait for each file to mount before feeding the next one so rapid consecutive
            # DOM.setFileInputFiles calls do not overwrite React's in-flight upload state.
            deadline = time.monotonic() + max(35.0, 15.0 * len(file_paths))
            attached_count = 0
            # Give cold tabs a short beat for React upload handlers to hydrate before first attach
            time.sleep(0.6)
            for expected, path in enumerate(file_paths, 1):
                try:
                    self._set_input_files([path], clear_first=True)
                except MuseGenerationError:
                    raise
                except Exception as e:
                    raise MuseGenerationError("Failed to attach reference file; generation stopped") from e
                retry_at = time.monotonic() + 7.0
                retries = 0
                while time.monotonic() < deadline:
                    attached_count = int(self.page.js(self._ATTACHED_COUNT_JS) or 0)
                    if attached_count >= expected:
                        break
                    if retries < 2 and time.monotonic() >= retry_at:
                        retries += 1
                        retry_at = time.monotonic() + 8.0
                        try:
                            self._set_input_files([path], clear_first=True)
                        except MuseGenerationError:
                            raise
                        except Exception as e:
                            raise MuseGenerationError("Failed to attach reference file; generation stopped") from e
                    time.sleep(0.3)
                else:
                    raise MuseGenerationError(
                        f"Reference upload not confirmed ({attached_count}/{len(file_paths)}); generation stopped")
                if expected < len(file_paths):
                    time.sleep(0.25)
            time.sleep(0.5)
            return {"dir": upload_dir, "hashes": hashes}
        except Exception:
            shutil.rmtree(upload_dir, ignore_errors=True)
            raise

    def _attach_image(self, image_data: str):
        """Backward-compatible single-reference wrapper."""
        self._attach_images([image_data])
    # ---------------- ----------------
    def generate(self, cookies: dict, prompt: str, expect: str = "image",
                 timeout: int = 240, expires: dict | None = None, account_id: str | None = None,
                 on_progress=None, reference_image: str | None = None,
                 reference_images: list[str] | None = None,
                 stop_event=None) -> dict:
        deadline = time.monotonic() + timeout
        self.ensure_page(cookies, expires, account_id=account_id)
        self.reset_thread(for_chat=False)
        self._scroll_bottom()
        refs = list(reference_images or ([] if not reference_image else [reference_image]))
        upload = self._attach_images(refs) if refs else None
        if not refs:
            self._clear_attachments()
        try:
            return self._generate_attached(prompt, expect, deadline, on_progress,
                                           stop_event, (upload or {}).get("hashes") or set())
        finally:
            if upload:
                shutil.rmtree(upload["dir"], ignore_errors=True)

    def _matching_new_attachments(self, expect: str, baseline_sources: set) -> list[dict]:
        """Return all new matching media attachments in DOM order (supports multi-clip responses)."""
        atts = self.attachments()
        out = []
        seen: set[str] = set()
        for a in atts:
            tid = (a.get("tid") or "").lower()
            has_video = bool(a.get("hasVideo"))
            src = a.get("src") or ""
            v_src = a.get("vSrc") or ""
            if expect == "video":
                is_match = (
                    has_video
                    or bool(v_src)
                    or ("video" in tid)
                    or src.endswith((".mp4", ".webm", ".mov"))
                )
                check_src = v_src if v_src else (
                    src if (src.endswith((".mp4", ".webm", ".mov")) or "video" in tid) else ""
                )
            else:
                is_match = ("image" in tid) or (not has_video and not src.endswith((".mp4", ".webm", ".mov")))
                check_src = src
            if not is_match or not check_src or check_src in baseline_sources or check_src in seen:
                continue
            seen.add(check_src)
            out.append(a)
        return out

    def _wait_turn_settle(self, deadline: float, stop_event=None):
        """If Muse is still streaming additional clips/images in the same turn, wait for Stop to clear."""
        quiet = 0
        while time.monotonic() < deadline:
            if stop_event is not None and stop_event.is_set():
                return
            try:
                has_stop = bool(self.page.js(
                    "Boolean(document.querySelector('[data-testid=\"hatch-composer-stop-button\"]')"
                    " || document.querySelector('button[aria-label*=\"Stop\" i]'))"
                ))
            except Exception:  # noqa: BLE001
                return
            if not has_stop:
                quiet += 1
                if quiet >= 2:
                    return
                time.sleep(0.5)
            else:
                quiet = 0
                time.sleep(1.5)

    def _extract_single_attachment(self, att: dict, expect: str, upload_hashes: set) -> tuple[dict | None, bool]:
        """Extract one attachment to media_dir. Returns (item_dict, is_uploaded_ref)."""
        data = mime = url = None
        selected_src = (att.get("vSrc") if expect == "video" else None) or att.get("src") or ""
        out_w, out_h = att.get("w"), att.get("h")
        viewer_downloaded_path = None
        if expect == "video" and not att.get("hasVideo") and not att.get("vSrc"):
            v_full = self._full_video_src(att)
            if v_full and v_full.get("src"):
                try:
                    data, mime, url = self.extract_bytes(v_full["src"], expect="video")
                    out_w, out_h = v_full.get("w") or out_w, v_full.get("h") or out_h
                    log.info("Fetched video from viewer %sx%s (%d bytes)", out_w, out_h, len(data))
                except Exception as exc:  # noqa: BLE001
                    data = mime = url = None
                    log.warning("Direct video blob fetch from viewer failed (%s); trying '...' -> Save", exc)
            if not data:
                viewer_downloaded_path = self._download_from_viewer()
            self._close_viewer()
            if viewer_downloaded_path:
                with open(viewer_downloaded_path, "rb") as f:
                    digest = hashlib.sha256(f.read()).hexdigest()
                if digest in upload_hashes:
                    os.remove(viewer_downloaded_path)
                    return None, True
                ext = os.path.splitext(viewer_downloaded_path)[1].lower() or ".mp4"
                name = f"{uuid.uuid4().hex}{ext}"
                dst = os.path.join(self.cfg.media_dir, name)
                shutil.move(viewer_downloaded_path, dst)
                return ({
                    "path": dst, "filename": name, "size": os.path.getsize(dst), "ext": ext, "mime": "video/mp4",
                    "kind": "video", "via": "viewer-save", "attachment": att.get("tid"),
                    "w": out_w, "h": out_h,
                }, False)
        full = self._full_image_src(att) if expect == "image" else None
        if full:
            try:
                data, mime, url = self.extract_bytes(full["src"], expect=expect)
                out_w, out_h = full["w"], full["h"]
                log.info("Fetched full-res image %sx%s (chat thumbnail %sx%s)", full["w"], full["h"], att.get("w"), att.get("h"))
            except Exception:  # noqa: BLE001
                data = mime = url = None
                log.warning("Failed to fetch full-res image; falling back to thumbnail")
            self._close_viewer()
        try:
            if not data:
                data, mime, url = self.extract_bytes(selected_src, expect=expect)
        except Exception:  # noqa: BLE001
            self._debug_dump("extract-fail")

        if data and hashlib.sha256(data).hexdigest() in upload_hashes:
            log.warning("Matched attachment is the uploaded reference; ignoring and continuing: %s", selected_src[:80])
            return None, True

        if data:
            ext = self._pick_ext(mime, url, expect)
            name = f"{uuid.uuid4().hex}{ext}"
            dst = os.path.join(self.cfg.media_dir, name)
            with open(dst, "wb") as f:
                f.write(data)
            kind = "video" if ext in (".mp4", ".webm", ".mov") else "image"
            if expect == "video" and kind != "video":
                raise MuseGenerationError(f"Expected video but extracted an image ({ext}); refusing image fallback")
            return ({
                "path": dst, "filename": name, "size": len(data), "ext": ext, "mime": mime,
                "kind": kind, "via": "blob", "attachment": att.get("tid"),
                "w": out_w, "h": out_h,
            }, False)

        path = self._download_fallback(selected_src)
        if not path:
            raise MuseGenerationError("Generated but failed to retrieve file")
        with open(path, "rb") as f:
            digest = hashlib.sha256(f.read()).hexdigest()
        if digest in upload_hashes:
            os.remove(path)
            log.warning("Downloaded file matches uploaded reference; ignoring and continuing")
            return None, True
        ext = os.path.splitext(path)[1].lower() or ".bin"
        name = f"{uuid.uuid4().hex}{ext}"
        dst = os.path.join(self.cfg.media_dir, name)
        shutil.move(path, dst)
        kind = "video" if ext in (".mp4", ".webm", ".mov") else "image"
        if expect == "video" and kind != "video":
            raise MuseGenerationError(f"Expected video but downloaded an image ({ext}); refusing image fallback")
        return ({
            "path": dst, "filename": name, "size": os.path.getsize(dst), "ext": ext, "mime": "",
            "kind": kind, "via": "download", "attachment": att.get("tid"),
            "w": att.get("w"), "h": att.get("h"),
        }, False)

    def _generate_attached(self, prompt: str, expect: str, deadline: float,
                           on_progress, stop_event, upload_hashes: set) -> dict:
        atts_before = self.attachments()
        baseline_sources = {a.get(k) for a in atts_before for k in ("src", "vSrc", "iSrc") if a.get(k)}
        base = atts_before[-1] if atts_before else {}
        baseline_src = base.get("src") or ""
        base_agent_cnt = self._agent_count()
        if time.monotonic() >= deadline:
            raise MuseGenerationError("Task preparation timed out before sending")
        sent_state = self._send(prompt)
        if sent_state not in ("clicked", "enter-sent"):
            log.warning("Initial prompt send unconfirmed (%s); dismissing popups and retrying once...", sent_state)
            self._dismiss_popups()
            time.sleep(1.2)
            sent_state = self._send(prompt)
        if sent_state not in ("clicked", "enter-sent"):
            raise MuseGenerationError("Prompt send not confirmed; generation stopped")
        os.makedirs(self.cfg.media_dir, exist_ok=True)
        while time.monotonic() < deadline:
            if stop_event is not None and stop_event.is_set():
                raise MuseGenerationError("Task cancelled")
            att = self._wait_attachment(
                baseline_src, max(0, deadline - time.monotonic()), expect, on_progress=on_progress,
                base_agent_cnt=base_agent_cnt, base_att_cnt=len(atts_before),
                stop_event=stop_event, baseline_sources=baseline_sources
            )
            if not att:
                self._debug_dump("no-attachment")
                raise MuseGenerationError("Generation timed out; no new output appeared")

            # Wait for the turn's Stop button to clear so multi-clip/multi-image replies finish rendering all cards.
            self._wait_turn_settle(deadline, stop_event=stop_event)
            candidates = self._matching_new_attachments(expect, baseline_sources) or [att]

            extracted: list[dict] = []
            saw_ref = False
            for cand in candidates:
                try:
                    item, is_ref = self._extract_single_attachment(cand, expect, upload_hashes)
                except Exception as exc:  # noqa: BLE001
                    if extracted:
                        log.warning("Skipping extra clip after %d extracted (%s)", len(extracted), exc)
                        continue
                    raise
                if is_ref:
                    saw_ref = True
                    baseline_sources |= {cand.get(k) for k in ("src", "vSrc", "iSrc") if cand.get(k)}
                    continue
                if item:
                    extracted.append(item)
                    baseline_sources |= {cand.get(k) for k in ("src", "vSrc", "iSrc") if cand.get(k)}

            if extracted:
                primary = dict(extracted[0])
                if len(extracted) > 1:
                    primary["items"] = extracted
                    log.info("Captured %d %s items from a single Muse turn", len(extracted), expect)
                return primary
            if saw_ref:
                time.sleep(0.1)
                continue
        raise MuseGenerationError("Page only returned the uploaded reference; no new output")

    @staticmethod
    def _pick_ext(mime: str, url: str, expect: str) -> str:
        m = (mime or "").lower()
        for key, ext in (("mp4", ".mp4"), ("webm", ".webm"), ("png", ".png"),
                         ("jpeg", ".jpg"), ("jpg", ".jpg"), ("webp", ".webp"),
                         ("gif", ".gif")):
            if key in m:
                return ext
        for e in (".mp4", ".webm", ".png", ".jpg", ".webp"):
            if e in (url or "").lower():
                return e
        return ".mp4" if expect == "video" else ".png"

    def _debug_dump(self, tag: str):
        try:
            info = self.page.js(
                "JSON.stringify({atts:[...document.querySelectorAll('" + ATT_SEL + "')]"
                ".map(function(a){var m=a.querySelector('img,video');return {"
                "tid:a.getAttribute('data-testid'),"
                "src:m?(m.currentSrc||m.src||'').slice(0,60):''};}),"
                "buttons:[...document.querySelectorAll('button,[role=button]')]"
                ".filter(b=>b.offsetParent!==null)"
                ".map(b=>b.getAttribute('aria-label')||b.innerText.trim().slice(0,20))"
                ".filter(Boolean).slice(-40),"
                "tail:document.body.innerText.slice(-500)})")
            with open(os.path.join(self.cfg.data_dir, f"debug-{tag}.json"), "w",
                      encoding="utf-8") as f:
                f.write(str(info))
        except Exception:  # noqa: BLE001
            pass
