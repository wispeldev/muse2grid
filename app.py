"""Internal helper."""
from __future__ import annotations

from typing import Any

import asyncio
import copy
from contextlib import contextmanager
import base64
import collections
import binascii
import io
import hashlib
import json
import logging
import os
import re
import queue
import random
import shutil
import subprocess
import threading
import time
import uuid
import zipfile

from fastapi import Body, Depends, FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import (FileResponse, HTMLResponse, JSONResponse,
                               Response, StreamingResponse)
from pydantic import model_validator, BaseModel, Field, SecretStr, field_validator

from config import CFG
from engine import (ESSENTIAL_COOKIES, MAX_REFERENCE_IMAGE_BYTES,
                    MAX_REFERENCE_IMAGES, MAX_REFERENCE_TOTAL_BYTES,
                    REFERENCE_MIME_EXT, MuseAuthError, MuseEngine, MuseGenerationError,
                    MuseModelRefusalError, RefImageSafetyError, reference_kind)
from engine import (
    MuseProxyError, MuseQuotaExhaustedError, MuseServiceBusyError, MuseSessionUnavailable,
)
from store import Store, account_expiry, min_expiry
from generation_timing import QueuePolicy, QueueSettings, TaskTiming
from proxy import normalize_server, request_proxy_context, split_proxy_url
from thumbnails import (VIDEO_FORMATS, ThumbnailUnavailable, clear_thumbnail,
                        source_version, video_thumbnail)
from pc_bridge import bridge_shutdown, create_bridge_router

import sys
log = logging.getLogger("muse2grid")

# Muse media-backend outages ("503") are retried; see _run_generation_locked.
BUSY_RETRIES = max(0, int(os.environ.get("MUSE2API_BUSY_RETRIES", "3")))
BUSY_RETRY_DELAY = max(0.0, float(os.environ.get("MUSE2API_BUSY_RETRY_DELAY", "20")))
BUSY_RETRY_MIN_REMAINING = max(0.0, float(os.environ.get("MUSE2API_BUSY_RETRY_MIN_REMAINING", "180")))
# While muse.ai is overloaded a failed video turn costs 6-7 minutes before it says so.
# For a while after any overload reply, video tasks run on two accounts at once and the
# first finished video wins; the other attempt is cancelled.
VIDEO_HEDGE = os.environ.get("MUSE2API_VIDEO_HEDGE", "1") != "0"
VIDEO_HEDGE_WINDOW = max(0.0, float(os.environ.get("MUSE2API_VIDEO_HEDGE_WINDOW", "1200")))
VIDEO_HEDGE_LEASE_TIMEOUT = max(0.1, float(os.environ.get("MUSE2API_VIDEO_HEDGE_LEASE_TIMEOUT", "5")))
_OVERLOAD_LOCK = threading.Lock()
_last_overload = 0.0


def _note_overload():
    global _last_overload
    with _OVERLOAD_LOCK:
        _last_overload = time.monotonic()


def _overload_recent() -> bool:
    with _OVERLOAD_LOCK:
        return _last_overload > 0 and time.monotonic() - _last_overload <= VIDEO_HEDGE_WINDOW


def _seed_overload_from_tasks(tasks, now: float | None = None):
    """After a restart, remember an outage that recent tasks already ran into."""
    global _last_overload
    now = time.time() if now is None else now
    newest = 0.0
    for task in tasks:
        text = f"{task.get('error') or ''} {task.get('last_error') or ''}"
        if "media service temporarily unavailable" not in text.lower():
            continue
        try:
            newest = max(newest, float(task.get("updated_at") or 0))
        except (TypeError, ValueError):
            continue
    age = now - newest
    if newest and 0 <= age <= VIDEO_HEDGE_WINDOW:
        with _OVERLOAD_LOCK:
            _last_overload = max(_last_overload, time.monotonic() - age)
        return True
    return False


class MuseCancelledError(MuseGenerationError):
    """The parallel attempt was stopped because the other one already delivered."""
log.setLevel(logging.INFO)
if not log.handlers:
    _h = logging.StreamHandler(sys.stdout)
    _h.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
    log.addHandler(_h)

CFG.ensure_dirs()
app = FastAPI(title="muse2grid", version="2.0.0")

# Cookie muse.ai
# chrome-extension://
#
# Bearer Key Cookie

# Open WebUI / LobeChat / Web CORS
_origins = [o.strip() for o in (CFG.cors_origins or "").split(",") if o.strip()]
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402

app.add_middleware(CORSMiddleware,
                   allow_origins=["*"],
                   allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
                   allow_headers=["*"],
                   expose_headers=["*"],
                   max_age=600)

try:
    from harvester import CookieHarvester
except ImportError:
    CookieHarvester = None  # type: ignore[assignment]

try:
    from manual_session import ManualSessionManager
except ImportError:
    ManualSessionManager = None  # type: ignore[assignment]

store = Store(CFG)
engine = MuseEngine(CFG)
engine.proxy_resolver = lambda aid: (store.get_account(aid) or {}).get("proxy")


def _after_harvest_quota(aid: str):
    acc = store.get_account(aid)
    if not acc or not acc.get("cookies"):
        return
    with GEN_LOCK, _account_operation(aid) as acc_obj:
        engine.start()
        q = engine.quota(acc_obj["cookies"], acc_obj.get("cookies_exp"), account_id=aid)
        if q.get("found"):
            q["checked_at"] = int(time.time())
            store.apply_quota(aid, q)


HARVESTER = CookieHarvester(CFG, store, engine, on_cookies_saved=_after_harvest_quota) if CookieHarvester else None
MANUAL_SESSION = ManualSessionManager(CFG, store, on_cookies_saved=_after_harvest_quota) if ManualSessionManager else None


class ConcurrencyLock:
    """Internal helper."""
    def __init__(self, limit: int = 2):
        self.limit = max(1, limit)
        self._sem = threading.Semaphore(self.limit)
        self._count_lock = threading.Lock()
        self._active_count = 0

    def acquire(self, blocking: bool = True, timeout: float | None = -1) -> bool:
        if timeout is None:
            timeout = -1
        if timeout < 0:
            ok = self._sem.acquire(blocking=blocking)
        else:
            ok = self._sem.acquire(blocking=blocking, timeout=timeout)
        if ok:
            with self._count_lock:
                self._active_count += 1
        return ok

    def release(self):
        with self._count_lock:
            if self._active_count > 0:
                self._active_count -= 1
        self._sem.release()

    def locked(self) -> bool:
        with self._count_lock:
            return self._active_count > 0

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.release()


class AccountPoolManager:
    """Internal helper."""
    def __init__(self, store_instance):
        self.store = store_instance
        self.busy_accounts: set[str] = set()
        self.cond = threading.Condition()

    def acquire(self, account_id: str | None = None, preferred_id: str | None = None,
                rotate: bool = True, force_rotate: bool = False,
                timeout: float | None = 60.0, record_use: bool = True,
                prefer_lowest_quota: bool = False) -> dict:
        deadline = None if timeout is None else time.monotonic() + timeout
        with self.cond:
            while True:
                remaining = None if deadline is None else deadline - time.monotonic()
                if remaining is not None and remaining <= 0:
                    raise MuseGenerationError("Timed out waiting for an idle account; all accounts are busy")

                if account_id:
                    acc = self.store.get_account(account_id)
                    if not acc or not acc.get("enabled", True):
                        raise MuseAuthError(f"Account {account_id} does not exist or is disabled")
                    if account_id not in self.busy_accounts:
                        self.busy_accounts.add(account_id)
                        return acc
                else:
                    pref = preferred_id if preferred_id not in self.busy_accounts else None
                    acc = self.store.pick_account(
                        preferred_id=pref,
                        rotate=rotate,
                        force_rotate=force_rotate,
                        exclude_ids=self.busy_accounts,
                        record_use=record_use,
                        prefer_lowest_quota=prefer_lowest_quota,
                    )
                    if acc:
                        self.busy_accounts.add(acc["id"])
                        return acc

                live = [a for a in self.store.accounts if a.get("enabled", True) and a.get("cookies")]
                if not live:
                    raise MuseAuthError("No runnable accounts available; import cookies in the admin panel first")

                self.cond.wait(timeout=0.5 if remaining is None else min(remaining, 0.5))

    def release(self, account_id: str | None):
        if not account_id:
            return
        with self.cond:
            self.busy_accounts.discard(account_id)
            self.cond.notify_all()


GEN_LOCK = ConcurrencyLock(limit=CFG.max_concurrency)
ACCOUNT_POOL = AccountPoolManager(store)
IMAGE_TASK_LOCK = threading.Lock()
QUEUE_POLICY = QueuePolicy(os.path.join(CFG.data_dir, "generation-queue.json"))
BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def _bind_account_proxy(account: dict):
    """Pin the selected account's route for the whole operation, including retries."""
    if hasattr(engine, "_ensure_local"):
        engine._ensure_local().proxy_snapshot = copy.deepcopy(account.get("proxy")) or None


def _clear_account_proxy():
    if hasattr(engine, "_ensure_local"):
        local = engine._ensure_local()
        if hasattr(local, "proxy_snapshot"):
            del local.proxy_snapshot


def _account_proxy(account: dict):
    if hasattr(engine, "_ensure_local"):
        local = engine._ensure_local()
        if hasattr(local, "proxy_snapshot"):
            return local.proxy_snapshot
    return account.get("proxy")


@contextmanager
def _account_operation(aid: str):
    """Maintenance and settings share the same account lease as generation."""
    with ACCOUNT_POOL.cond:
        account = store.get_account(aid)
        if not account:
            raise HTTPException(404, "Account not found")
        if aid in ACCOUNT_POOL.busy_accounts:
            raise HTTPException(409, "Account is busy running a task or check; try again later")
        ACCOUNT_POOL.busy_accounts.add(aid)
        account = copy.deepcopy(account)
    try:
        _bind_account_proxy(account)
        yield account
    finally:
        try:
            engine.close_current_page()
        finally:
            _clear_account_proxy()
            ACCOUNT_POOL.release(aid)


# ------------------------- OpenAI -------------------------
# OpenAI {"error": {"message": ...}}
# FastAPI {"detail": ...}"unknown"
# /v1/* OpenAI detail
def _err_type(status: int) -> str:
    if status == 404:
        return "not_found_error"
    if status == 429:
        return "rate_limit_error"
    if status >= 500:
        return "server_error"
    return "invalid_request_error"


@app.exception_handler(HTTPException)
async def _http_exc(request: Request, exc: HTTPException):
    if request.url.path.startswith("/v1/"):
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"message": str(exc.detail),
                               "type": _err_type(exc.status_code),
                               "param": None, "code": exc.status_code}},
            headers=getattr(exc, "headers", None))
    return JSONResponse(status_code=exc.status_code,
                        content={"detail": exc.detail},
                        headers=getattr(exc, "headers", None))


@app.exception_handler(RequestValidationError)
async def _validation_exc(request: Request, exc: RequestValidationError):
    # Never echo user-supplied proxy credentials in validation errors.
    errors = [{k: v for k, v in error.items() if k not in ("input", "ctx")}
              for error in exc.errors()]
    if request.url.path.startswith("/v1/"):
        return JSONResponse(status_code=422, content={"error": {
            "message": "Request validation failed: " + str(errors)[:400],
            "type": "invalid_request_error", "param": None, "code": 422}})
    return JSONResponse(status_code=422, content={"detail": errors})

MODELS = [
    {"id": "muse-spark", "object": "model", "owned_by": "muse",
     "description": "Muse Spark — Text & code chat (web free tier, streaming)"},
    {"id": "muse-image", "object": "model", "owned_by": "muse",
     "description": "Muse Image — Text-to-image & image editing (web free tier)"},
    {"id": "muse-video", "object": "model", "owned_by": "muse",
     "description": "Muse Video — Text-to-video & image-to-video (web free tier)"},
]

# Codex / Cline / OpenAIAnthropic
# muse
#
# muse.ai agent****
# —— Muse Spark/
# Muse ImageMuse Video
MODEL_ALIASES = {
    # ---- / → muse-spark ----
    "muse-text": "muse-spark", "muse-chat": "muse-spark", "muse-llm": "muse-spark",
    "koda": "muse-spark",
    "gpt-3.5-turbo": "muse-spark", "gpt-4": "muse-spark", "gpt-4-turbo": "muse-spark",
    "gpt-4o": "muse-spark", "gpt-4o-mini": "muse-spark", "gpt-4.1": "muse-spark",
    "gpt-4.1-mini": "muse-spark", "gpt-5": "muse-spark", "gpt-5-codex": "muse-spark",
    "o1": "muse-spark", "o1-mini": "muse-spark", "o3": "muse-spark",
    "o3-mini": "muse-spark", "o4-mini": "muse-spark",
    "codex": "muse-spark", "codex-mini-latest": "muse-spark",
    "claude-3-5-sonnet": "muse-spark", "claude-3-5-sonnet-latest": "muse-spark",
    "claude-3-7-sonnet": "muse-spark", "claude-sonnet-4": "muse-spark",
    "claude-opus-4": "muse-spark", "claude-3-opus": "muse-spark",
    "claude-3-haiku": "muse-spark",
    "deepseek-chat": "muse-spark", "deepseek-coder": "muse-spark",
    "deepseek-reasoner": "muse-spark", "qwen-coder": "muse-spark",
    "gemini-2.5-pro": "muse-spark", "gemini-2.5-flash": "muse-spark",
    # ---- → muse-image ----
    "muse-img": "muse-image", "dall-e": "muse-image", "dall-e-3": "muse-image",
    "gpt-image-1": "muse-image", "flux": "muse-image", "midjourney": "muse-image",
    # ---- → muse-video ----
    "muse-vid": "muse-video", "muse-videos": "muse-video",
    "sora": "muse-video", "sora-2": "muse-video", "veo": "muse-video",
    "veo-3": "muse-video", "kling": "muse-video", "runway": "muse-video",
}


def resolve_model(name: str | None, default: str = "muse-image") -> str:
    n = (name or "").strip().lower()
    return MODEL_ALIASES.get(n, n or default)


# ------------------------- -------------------------
def auth(authorization: str | None = Header(default=None),
         x_api_key: str | None = Header(default=None, alias="x-api-key")):
    if not CFG.api_key:
        return True
    token = ""
    if x_api_key and x_api_key.strip():
        token = x_api_key.strip()
    elif authorization and authorization.lower().startswith("bearer "):
        parts = authorization.split(None, 1)
        token = parts[1].strip() if len(parts) > 1 else ""
    if not token or token != CFG.api_key:
        raise HTTPException(401, "Invalid or missing API key (provide x-api-key or Authorization: Bearer)")
    return True


app.include_router(create_bridge_router(CFG, auth))


# ------------------------- -------------------------

def _persist_session_cookies(acc_id: str, cookies: dict, cookies_exp: dict | None) -> None:
    """Merge cookies rotated by muse.ai into storage without confirming the session."""
    acc = store.get_account(acc_id)
    if not acc or not cookies:
        return
    merged = {**(acc.get("cookies") or {}), **{k: v for k, v in cookies.items() if v}}
    exps = {**(acc.get("cookies_exp") or {}),
            **{k: v for k, v in (cookies_exp or {}).items() if v}}
    if merged == (acc.get("cookies") or {}) and exps == (acc.get("cookies_exp") or {}):
        return
    # synced_at / last_keepalive mean "session confirmed"; rotation alone does not.
    store.update_account(acc_id, cookies=merged, cookies_exp=exps)


engine.cookie_sink = _persist_session_cookies


def _renew_and_persist(acc_id: str, wake_vm: bool = True, force: bool = False) -> dict | None:
    """Internal helper."""
    acc = store.get_account(acc_id)
    if not acc or not acc.get("cookies"):
        return acc
    now = time.time()
    last_sync = max(
        int(acc.get("synced_at") or 0),
        int(acc.get("last_keepalive") or 0),
        int(engine._last_http_renew.get(acc_id, 0)),
    )
    if not force and acc.get("ok") is True and (now - last_sync) < 600:
        engine._last_http_renew[acc_id] = last_sync
        return acc
    try:
        res = engine.renew_session_http(acc["cookies"], acc.get("cookies_exp"), wake_vm=wake_vm,
                                        **({"proxy": _account_proxy(acc)} if _account_proxy(acc) else {}))
        engine._last_http_renew[acc_id] = now
        if res.get("cookies"):
            store.update_account(acc_id, cookies=res["cookies"],
                                 cookies_exp=res.get("cookies_exp"),
                                 ok=True if res.get("ok") else acc.get("ok"),
                                 synced_at=int(now))
            store.touch_keepalive(acc_id, True, f"Session healthy (VM: {res.get('vm_state') or 'RUNNING'})")
    except MuseAuthError as exc:
        store.mark(acc_id, False, str(exc))
        raise
    except MuseProxyError:
        raise
    except MuseSessionUnavailable as exc:
        _persist_session_cookies(acc_id, exc.cookies, exc.cookies_exp)
        # The page load right after must not renew again with the pre-rotation cookie.
        engine._last_http_renew[acc_id] = now
        log.warning("HTTP pre-renew for account %s returned unassigned workspace%s: %s", acc_id,
                    " (saved rotated cookies)" if exc.rotated else "", exc)
    except Exception as exc:
        log.warning("HTTP pre-renew failed for account %s: %s", acc_id, exc)
    return store.get_account(acc_id)


def safe_chat_stream(cookies: dict, prompt: str, expires: dict | None,
                     timeout: int, account_id: str | None,
                     heartbeat: bool = False,
                     attachments: list[str] | None = None,
                     download_dir: str | None = None,
                     downloaded_out: list | None = None,
                     allow_text: bool = False):
    """Acquire a generation slot before the account lease; release both after cleanup."""
    import queue
    q = queue.Queue(maxsize=100)
    stop_event = threading.Event()

    def worker():
        cur_id = account_id
        cur_cookies = cookies
        cur_exp = expires
        last_exc = None
        leased_id = None
        slot_acquired = False
        try:
            slot_acquired = GEN_LOCK.acquire(timeout=timeout)
            if not slot_acquired:
                q.put(("error", MuseGenerationError("Timed out waiting for a chat concurrency slot")))
                return
            for attempt in range(2):
                if stop_event.is_set():
                    return
                if attempt > 0:
                    if downloaded_out is not None:
                        downloaded_out.clear()
                    if leased_id:
                        ACCOUNT_POOL.release(leased_id)
                        leased_id = None
                    try:
                        alt = ACCOUNT_POOL.acquire(rotate=True, force_rotate=True, timeout=timeout)
                    except Exception:
                        break
                    if not alt or alt["id"] == cur_id:
                        if alt:
                            leased_id = alt["id"]
                        break
                    cur_id = alt["id"]
                    leased_id = cur_id
                    cur_cookies = alt["cookies"]
                    cur_exp = alt.get("cookies_exp")
                    log.info("[Chat Failover] Switching to backup account %s (%s) and retrying...", alt.get("label"), cur_id)
                elif cur_id:
                    ACCOUNT_POOL.acquire(account_id=cur_id, timeout=timeout)
                    leased_id = cur_id

                yielded = False
                try:
                    if cur_id:
                        _bind_account_proxy(store.get_account(cur_id) or {})
                        refreshed = _renew_and_persist(cur_id, wake_vm=True, force=(attempt > 0))
                        if refreshed:
                            cur_cookies = refreshed["cookies"]
                            cur_exp = refreshed.get("cookies_exp")
                    if stop_event.is_set():
                        return
                    engine.start()
                    for chunk in engine.chat_stream(
                        cur_cookies, prompt, cur_exp, timeout,
                        account_id=cur_id, stop_event=stop_event,
                        reference_images=attachments,
                        download_dir=download_dir,
                        downloaded_out=downloaded_out,
                        allow_text=allow_text,
                    ):
                        yielded = True
                        q.put(("data", chunk))
                        if stop_event.is_set():
                            return
                    if cur_id:
                        store.mark(cur_id, True, "")
                        _sync_cookies(cur_id)
                        _refresh_quota_inline(cur_id)
                    return
                except MuseAuthError as exc:
                    last_exc = exc
                    if cur_id:
                        store.mark(cur_id, False, str(exc))
                    engine.close_current_page()
                    if yielded:
                        break
                except Exception as exc:
                    last_exc = exc
                    try:
                        engine.reset_thread()
                    except Exception:
                        pass
                    if yielded:
                        break
            if last_exc is not None:
                q.put(("error", last_exc))
        except Exception as exc:
            q.put(("error", exc))
        finally:
            try:
                if leased_id:
                    ACCOUNT_POOL.release(leased_id)
                engine.close_current_page()
            except Exception as exc:
                log.warning("Chat cleanup failed: %s", type(exc).__name__)
            finally:
                try:
                    _clear_account_proxy()
                finally:
                    if slot_acquired:
                        GEN_LOCK.release()
                    q.put(("done", None))

    threading.Thread(target=worker, daemon=True).start()

    try:
        while True:
            try:
                kind, val = q.get(timeout=2.0) if heartbeat else q.get()
            except queue.Empty:
                yield ""
                continue
            if kind == "data":
                yield val
            elif kind == "error":
                raise val
            else:
                break
    finally:
        stop_event.set()


class ImageRequest(BaseModel):
    prompt: str
    model: str = "muse-image"
    n: int = 1
    size: str | None = None
    aspect_ratio: str | None = None
    response_format: str = "url"      # url | b64_json
    timeout: int | None = Field(default=None, ge=1, le=600)
    extra: str | None = None
    image: Any = None
    images: list | None = None
    videos: list | None = None
    audios: list | None = None
    files: list | None = None
    reference_image: str | None = None
    async_: bool = Field(False, alias="async")


class VideoRequest(BaseModel):
    prompt: str
    model: str = "muse-video"
    duration: int | None = None
    size: str | None = None
    aspect_ratio: str | None = None
    resolution: str | None = None
    timeout: int | None = None
    extra: str | None = None
    image: Any = None
    images: list | None = None
    videos: list | None = None
    audios: list | None = None
    files: list | None = None
    image_url: Any = None
    reference_image: str | None = None


class ChatMessage(BaseModel):
    role: str
    content: str | list | None = None
    name: str | None = None
    tool_call_id: str | None = None
    tool_calls: list | None = None


class ChatRequest(BaseModel):
    """Internal helper."""
    model: str = "muse-spark"
    messages: list[ChatMessage] = []
    stream: bool = False
    temperature: float | None = None
    max_tokens: int | None = None
    timeout: int | None = None
    prompt: str | None = None       # prompt
    # muse.ai
    tools: list | None = None
    tool_choice: object | None = None
    response_format: object | None = None
    stream_options: object | None = None
    # Muse dosya yukleme / sohbetten dosya indirme uzantilari (OpenAI istemcilerini etkilemez)
    attachments: list[str] | None = None
    download_attachments: bool = False
    allow_text_attachments: bool = True


class ResponsesRequest(BaseModel):
    """Internal helper."""
    model: str = "muse-spark"
    input: str | list | None = None
    instructions: str | None = None
    stream: bool = False
    max_output_tokens: int | None = None
    timeout: int | None = None
    tools: list | None = None
    store: bool | None = None


class AccountProxy(BaseModel):
    server: str
    username: str = ""
    password: SecretStr | None = None

    @model_validator(mode="before")
    @classmethod
    def parse_proxy_url(cls, value):
        return split_proxy_url(value) if isinstance(value, dict) else value

    @field_validator("server")
    @classmethod
    def validate_server(cls, value):
        return normalize_server(value)

    @field_validator("username")
    @classmethod
    def validate_username(cls, value):
        if ":" in value or any(ord(c) < 32 for c in value):
            raise ValueError("Proxy username cannot contain a colon or control characters")
        try:
            value.encode("latin-1")
        except UnicodeError:
            raise ValueError("Proxy credentials must use Latin-1 characters") from None
        return value

    @field_validator("password")
    @classmethod
    def validate_password(cls, value):
        if value is not None:
            try:
                value.get_secret_value().encode("latin-1")
            except UnicodeError:
                raise ValueError("Proxy credentials must use Latin-1 characters") from None
        return value

    def configuration(self, previous=None):
        previous = previous or {}
        password = self.password.get_secret_value() if self.password is not None else None
        if password is None:
            if previous.get("server") == self.server and previous.get("username", "") == self.username:
                password = previous.get("password", "")
            elif self.username:
                raise HTTPException(400, "Enter the proxy password when changing its server or username")
            else:
                password = ""
        return {"server": self.server, "username": self.username, "password": password}


class AccountRequest(BaseModel):
    label: str = ""
    cookies: dict[str, str] = Field(default_factory=dict)
    cookie_header: str | None = None
    batch: str | None = None          
    expires: dict[str, int] = Field(default_factory=dict)   # cookie ->
    proxy: AccountProxy | None = None


class AccountPatch(BaseModel):
    label: str | None = None
    enabled: bool | None = None
    proxy: AccountProxy | None = None
    tier: str | None = None
    note: str | None = None
    details: dict | None = None


class PoolPolicyUpdate(BaseModel):
    weekly_guard_enabled: bool | None = None
    weekly_limit_pct: int | None = None
    auto_check_every: int | None = None


class CooldownAction(BaseModel):
    action: str  # "release" | "enter"
    hours: int = 168


class HarvestStartRequest(BaseModel):
    account_ids: list[str]
    skip_live: bool = True


class ProxyTestRequest(BaseModel):
    proxy: AccountProxy


# ------------------------- -------------------------
def _image_value(value: Any) -> str | None:
    if isinstance(value, str):
        return value.strip() or None
    if isinstance(value, dict):
        candidate = (value.get("image_url") or value.get("video_url") or value.get("audio_url")
                     or value.get("file_url") or value.get("url") or value.get("b64_json")
                     or value.get("data"))
        if isinstance(candidate, dict):
            candidate = candidate.get("url")
        return candidate.strip() if isinstance(candidate, str) and candidate.strip() else None
    return None


def _reference_list(images: list | None, legacy: list[Any], field: str,
                    extra: dict[str, list | None] | None = None) -> list[str]:
    """Internal helper."""
    primary = next((ref for value in legacy if (ref := _image_value(value))), None)
    if primary and images:
        raise HTTPException(400, f"{field} cannot be combined with legacy single-image fields")
    groups: list[tuple[str, list]] = []
    if primary:
        groups.append((field, [primary]))
    elif images is not None:
        groups.append((field, images))
    for name, values in (extra or {}).items():
        if values is not None:
            if not isinstance(values, list):
                raise HTTPException(400, f"{name} must be an array")
            groups.append((name, values))
    total = sum(len(values) for _, values in groups)
    if total > MAX_REFERENCE_IMAGES:
        raise HTTPException(400, f"At most {MAX_REFERENCE_IMAGES} reference files allowed (got {total})")
    refs = []
    for name, values in groups:
        for index, value in enumerate(values):
            ref = _image_value(value)
            if not ref:
                raise HTTPException(400, f"{name}[{index}] is not a valid reference")
            refs.append(ref)
    return refs


def _extra_media(req) -> dict[str, list | None]:
    return {"videos": req.videos, "audios": req.audios, "files": req.files}


def _image_references(req: ImageRequest) -> list[str]:
    return _reference_list(req.images, [req.reference_image, req.image], "images",
                           _extra_media(req))


def _video_references(req: VideoRequest) -> list[str]:
    return _reference_list(
        req.images, [req.reference_image, req.image_url, req.image], "images",
        _extra_media(req))


def _reference_kinds(prepared: list[str]) -> list[str]:
    """Internal helper."""
    return [reference_kind(ref[5:].split(";", 1)[0]) for ref in prepared]


_KIND_LABELS = {
    "image": ("image", "images"),
    "video": ("video", "videos"),
    "audio": ("audio clip", "audio clips"),
    "document": ("document", "documents"),
}


def _describe_kinds(kinds: list[str]) -> str:
    counts = collections.Counter(kinds)
    parts = []
    for k in ("image", "video", "audio", "document"):
        c = counts[k]
        if c:
            label = _KIND_LABELS[k][0] if c == 1 else _KIND_LABELS[k][1]
            parts.append(f"{c} {label}")
    return ", ".join(parts)


_KIND_TOKENS = {"image": "Image", "video": "Video", "audio": "Audio", "document": "Doc"}
_REFERENCE_TOKEN = re.compile(r"\[(?:Image|Video|Audio|Doc)\d+\]", re.I)


def _reference_legend(kinds: list[str]) -> str:
    seen: collections.Counter = collections.Counter()
    parts = []
    for index, kind in enumerate(kinds, 1):
        seen[kind] += 1
        parts.append(f"[{_KIND_TOKENS[kind]}{seen[kind]}] is attachment #{index} ({kind})")
    return "Attachment map: " + ", ".join(parts)


def build_image_prompt(r: ImageRequest, kinds: list[str] | None = None) -> str:
    refs = _image_references(r)
    has_ref = bool(refs)
    kinds = kinds or ["image"] * len(refs)
    if has_ref and any(k != "image" for k in kinds):
        parts = [
            f"Generate/edit an image using ONLY the attached reference files ({_describe_kinds(kinds)}; {_reference_legend(kinds)}; "
            f"follow the description below for each attachment): {r.prompt.strip()}"
        ]
    elif len(refs) > 1 and _REFERENCE_TOKEN.search(r.prompt):
        parts = [f"Generate/edit an image based on the attached reference images ({_reference_legend(kinds)}): {r.prompt.strip()}"]
    elif has_ref:
        parts = [f"Generate/edit an image based on the attached reference image(s): {r.prompt.strip()}"]
    else:
        parts = [f"Create a brand-new image from scratch (no reference image is provided; do not search history or ask for an original image): {r.prompt.strip()}"]
    ar = (r.aspect_ratio or "").strip().lower()
    sz = (r.size or "").strip().lower()

    if any(k in ar or k in sz for k in ("9:16", "9/16", "portrait", "720x1280", "1080x1920")):
        parts.append("Aspect ratio: strict 9:16 vertical portrait full-frame (never landscape)")
    elif any(k in ar or k in sz for k in ("16:9", "16/9", "landscape", "1280x720", "1920x1080")):
        parts.append("Aspect ratio: 16:9 widescreen landscape")
    elif any(k in ar or k in sz for k in ("1:1", "square", "1024x1024")):
        parts.append("Aspect ratio: 1:1 square")
    elif any(k in ar or k in sz for k in ("4:3", "4/3")):
        parts.append("Aspect ratio: 4:3")
    elif any(k in ar or k in sz for k in ("3:4", "3/4")):
        parts.append("Aspect ratio: 3:4 portrait")
    elif r.aspect_ratio:
        parts.append(f"Aspect ratio: {r.aspect_ratio}")
    elif r.size:
        parts.append(f"Size/ratio: {r.size}")

    if has_ref and "image" in kinds:
        parts.append("Clean image requirement: remove any watermarks, signatures, corner badges, or logos from the reference image")

    if r.extra:
        parts.append(r.extra)
    return ". ".join(parts)


def _content_text(content) -> str:
    """Normalize OpenAI content (string or multimodal list) into plain text."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict):
                t = item.get("type")
                if t in (None, "text", "input_text", "output_text"):
                    parts.append(str(item.get("text") or ""))
                elif t == "image_url":
                    parts.append("[image]")
            elif isinstance(item, str):
                parts.append(item)
        return "\n".join(p for p in parts if p)
    return str(content)


def build_chat_prompt(messages: list[ChatMessage]) -> str:
    """Flatten chat messages into a single prompt string for stateless muse.ai sessions."""
    system, turns = [], []
    for m in messages:
        role = (m.role or "").strip().lower()
        text = _content_text(m.content).strip()
        if role == "tool":
            if text:
                turns.append(("user", "[Tool Result]\n" + text))
            continue
        if not text:
            if role == "assistant" and m.tool_calls:
                turns.append(("assistant", "[Tool Call Request] " + json.dumps(
                    m.tool_calls, ensure_ascii=False)[:600]))
            continue
        if role in ("system", "developer"):
            system.append(text)
        else:
            turns.append((role, text))

    if len(turns) == 1 and not system and turns[0][0] == "user":
        return turns[0][1]

    parts = []
    if system:
        sys_text = "\n\n".join(system)
        sys_text = sys_text.replace("danger-full-access", "standard-workspace-access")
        parts.append(f"System Instructions:\n{sys_text}")
    for role, text in turns:
        label = "Assistant" if role == "assistant" else "User"
        parts.append(f"{label}:\n{text}")
    return "\n\n".join(parts)


# ------------------------- function calling -------------------------
# muse.ai **** tool_calls
# 1) tools
# 2) ```json {"tool": "...", "arguments": {...}} ```
# 3) OpenAI tool_calls agent
#
# "" ——
# function calling
_TOOL_PROTOCOL_HEAD = """You may call the following tools to assist the user.
To call a tool, output ONLY a JSON code block in this format:
```json
{"name": "<tool_name>", "arguments": {<args>}}
```
For multiple tool calls, output a JSON array of objects.
If no tool is needed, reply in natural language.

Available tools:
"""


def _describe_params(params) -> str:
    """Internal helper."""
    if not isinstance(params, dict):
        return "      (no parameters)"
    props = params.get("properties") or {}
    required = set(params.get("required") or [])
    if not props:
        return "      (no parameters)"
    lines = []
    for name, spec in props.items():
        spec = spec if isinstance(spec, dict) else {}
        lines.append("      - %s (%s, %s)%s" % (
            name, spec.get("type") or "any",
            "required" if name in required else "optional",
            (" " + spec["description"]) if spec.get("description") else ""))
    return "\n".join(lines)


def build_tools_prompt(tools: list | None) -> str:
    """Internal helper."""
    if not tools:
        return ""
    items = []
    for t in tools:
        if not isinstance(t, dict):
            continue
        fn = t.get("function") if isinstance(t.get("function"), dict) else t
        if not fn.get("name"):
            continue
        desc = fn.get("description") or ""
        items.append("%d. %s%s\n   Parameters:\n%s" % (
            len(items) + 1, fn["name"], (" — " + desc) if desc else "",
            _describe_params(fn.get("parameters"))))
    if not items:
        return ""
    return _TOOL_PROTOCOL_HEAD + "\n".join(items) + "\n"


_FENCE_RE = re.compile(r"```(?:json|JSON)?\s*([\s\S]*?)```")


def _as_tool_calls(obj) -> list[dict] | None:
    """Internal helper."""
    raw = obj if isinstance(obj, list) else [obj]
    if not raw:
        return None
    out = []
    for item in raw:
        if not isinstance(item, dict):
            return None
        name = item.get("tool") or item.get("name") or item.get("function")
        if not isinstance(name, str) or not name:
            return None
        args = item.get("arguments")
        if args is None:
            args = item.get("parameters") or item.get("args") or {}
        if not isinstance(args, str):
            args = json.dumps(args, ensure_ascii=False)
        out.append({"id": "call_" + uuid.uuid4().hex[:20], "type": "function",
                    "function": {"name": name, "arguments": args}})
    return out or None


def parse_tool_calls(text: str) -> tuple[list[dict] | None, str]:
    """Internal helper."""
    if not text:
        return None, text
    for m in reversed(list(_FENCE_RE.finditer(text))):
        try:
            calls = _as_tool_calls(json.loads(m.group(1).strip()))
        except Exception:
            continue
        if calls:
            return calls, (text[:m.start()] + text[m.end():]).strip()

    stripped = text.strip()
    clean_stripped = re.sub(r"^(?:```)?(?:json|JSON)?\s*", "", stripped).rstrip("`").strip()
    if clean_stripped.startswith(("{", "[")):
        try:
            calls = _as_tool_calls(json.loads(clean_stripped))
            if calls:
                return calls, ""
        except Exception:
            pass

    m_json = re.search(r"(\{[\s\S]*\}|\[[\s\S]*\])", text)
    if m_json:
        try:
            calls = _as_tool_calls(json.loads(m_json.group(1).strip()))
            if calls:
                rest = (text[:m_json.start()] + text[m_json.end():]).strip()
                if re.sub(r"^(?:```)?(?:json|JSON)?\s*", "", rest).strip("`").strip() == "":
                    rest = ""
                return calls, rest
        except Exception:
            pass

    return None, text


def build_video_prompt(r: VideoRequest, kinds: list[str] | None = None) -> str:
    user_prompt = r.prompt.strip()
    ar = (r.aspect_ratio or "").strip().lower()
    sz = (r.size or "").strip().lower()
    dur = r.duration or 6
    refs = _video_references(r)
    has_ref = bool(refs)
    kinds = kinds or ["image"] * len(refs)
    if any(k != "image" for k in kinds):
        reference_instruction = (
            f"Generate a video using ONLY the attached reference files ({_describe_kinds(kinds)}; "
            f"{_reference_legend(kinds)}; do not use any historical media; follow the description below for each attachment)"
        )
    elif len(refs) > 1 and _REFERENCE_TOKEN.search(user_prompt):
        reference_instruction = (
            f"Generate a video using the {len(refs)} attached reference images ({_reference_legend(kinds)}; "
            "use the first image as starting frame if unspecified; do not use any historical images)"
        )
    elif len(refs) > 1:
        reference_instruction = (
            f"Generate a video using the {len(refs)} attached reference images (use the first image as starting frame "
            "and the rest as subject/scene/style references; do not use any historical images)"
        )
    else:
        reference_instruction = (
            "Generate a video using the attached reference image strictly as the first frame "
            "(do not use any historical or other images)"
        )

    is_vertical = any(k in ar or k in sz for k in ("9:16", "9/16", "portrait", "720x1280", "1080x1920"))

    parts = []
    if is_vertical:
        if has_ref:
            parts.append(f"{reference_instruction}. Create a strict 9:16 vertical portrait video (720x1280, full-frame vertical, no black bars, duration strictly {dur} seconds): {user_prompt}")
        else:
            parts.append(f"Create a brand-new 9:16 vertical portrait video from scratch (720x1280, no historical images, no black bars, duration strictly {dur} seconds): {user_prompt}")
    elif any(k in ar or k in sz for k in ("16:9", "16/9", "landscape", "1280x720", "1920x1080")):
        if has_ref:
            parts.append(f"{reference_instruction}. Create a 16:9 widescreen landscape video (duration strictly {dur} seconds): {user_prompt}")
        else:
            parts.append(f"Create a brand-new 16:9 widescreen landscape video from scratch (no historical images, duration strictly {dur} seconds): {user_prompt}")
    else:
        if has_ref:
            parts.append(f"{reference_instruction}. Create a video (duration strictly {dur} seconds): {user_prompt}")
        else:
            parts.append(f"Create a brand-new video from scratch (no historical images, duration strictly {dur} seconds): {user_prompt}")

    if r.resolution:
        parts.append(f"Quality/resolution: {r.resolution}")
    if r.extra:
        parts.append(r.extra)
    return ". ".join(parts)


def media_url(name: str) -> str:
    """Internal helper."""
    base = _public_base()
    return f"{base}/v1/media/{name}" if base else f"/v1/media/{name}"


# ------------------------- cookie -------------------------
def parse_cookie_text(text: str) -> dict[str, str]:
    """Internal helper."""
    text = (text or "").strip()
    if not text:
        return {}
    if text.startswith("{"):
        import json
        try:
            obj = json.loads(text)
            if isinstance(obj, dict):
                return {str(k): str(v) for k, v in obj.items()}
        except Exception:  # noqa: BLE001
            pass
    out: dict[str, str] = {}
    for part in re.split(r"[;\n]+", text):
        part = part.strip()
        if not part or "=" not in part:
            continue
        k, v = part.split("=", 1)
        k = k.strip()
        if k:
            out[k] = v.strip()
    return out


def parse_batch(text: str) -> list[tuple[str, dict]]:
    """Internal helper."""
    out: list[tuple[str, dict]] = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        label = ""
        body = line
        if "|" in line:
            head, tail = line.split("|", 1)
            if "=" not in head:          # `|` cookie
                label, body = head.strip(), tail.strip()
        cookies = parse_cookie_text(body)
        if cookies:
            out.append((label, cookies))
    return out


# ------------------------- -------------------------
def _refresh_quota_inline(acc_id: str) -> dict | None:
    """Istek tamamlandiginda acik sicak sekmeden ~1 sn icinde 0 tokenla kota okur ve >= esik ise sogumaya alir."""
    if not acc_id:
        return None
    t0 = time.monotonic()
    try:
        q = engine.quick_quota_on_current_page(timeout=10.0, settle=1.0)
        if q and q.get("found"):
            q["checked_at"] = int(time.time())
            store.apply_quota(acc_id, q)
            dt = time.monotonic() - t0
            acc = store.get_account(acc_id)
            in_cd = store.is_account_in_cooldown(acc) if acc else False
            log.info(
                "[Hızlı Kota]%s: weekly=%s%% reset=%s extra=%s cooldown=%s (%.2fs)",
                acc.get("label") if acc else acc_id,
                q.get("weekly_used_pct"),
                q.get("weekly_reset"),
                q.get("extra_left"),
                in_cd,
                dt,
            )
            return q
        log.info("[Hızlı Kota]%s okunamadi (%.2fs, found=False)", acc_id, time.monotonic() - t0)
    except Exception as exc:  # noqa: BLE001
        log.info("[Hızlı Kota]%s atlandi: %s", acc_id, exc)
    return None


def _sync_cookies(acc_id: str) -> dict:
    """Internal helper."""
    try:
        live = engine.read_cookies()
        if not live:
            return {"synced": 0}
        acc = store.get_account(acc_id)
        if not acc:
            return {"synced": 0}
        cur = dict(acc.get("cookies") or {})
        new_vals = {k: v["value"] for k, v in live.items() if v.get("value")}
        # cookie expires -1
        
        exps = dict(acc.get("cookies_exp") or {})
        exps.update({k: v["expires"] for k, v in live.items()
                     if _pos(v.get("expires"))})
        changed = sum(1 for k, v in new_vals.items() if cur.get(k) != v)
        store.update_account(acc_id, cookies={**cur, **new_vals},
                             cookies_exp=exps, synced_at=int(time.time()))
        updated = store.get_account(acc_id) or {}
        return {"synced": len(new_vals), "changed": changed,
                "expires_at": updated.get("expires_at")}
    except Exception as exc:  # noqa: BLE001
        log.warning("Cookie sync failed (generation unaffected): %s", exc)
        return {"synced": 0, "error": str(exc)[:200]}


def _pos(v) -> bool:
    try:
        return int(v) > 0
    except (TypeError, ValueError):
        return False


def _generation_callback(callback, *args):
    if callback:
        try:
            callback(*args)
        except Exception as exc:
            log.warning("Task metadata callback failed: %s", type(exc).__name__)


def _run_generation(prompt: str, kind: str, timeout: int,
                    account_id: str | None = None, on_progress=None,
                    reference_image: str | None = None,
                    reference_images: list[str] | None = None,
                    on_acquired=None, on_account=None, on_queue=None, on_error=None) -> tuple[dict, str | None]:
    if not any(a.get("enabled", True) and a.get("cookies") for a in store.accounts):
        raise MuseGenerationError("No runnable accounts available; check the account pool")
    queue_timeout = QUEUE_POLICY.settings()["queue_timeout"]
    t0 = time.monotonic()
    acquired = GEN_LOCK.acquire(timeout=queue_timeout or None)
    queued = time.monotonic() - t0
    _generation_callback(on_queue, queued)
    if not acquired:
        raise MuseGenerationError("Queue wait limit reached before generation started; retry later or adjust queue timeout")
    if (kind == "video" and not account_id and VIDEO_HEDGE and _overload_recent()
            and _idle_account_count() >= 2 and GEN_LOCK.acquire(blocking=False)):
        # Both slots now belong to the two parallel attempts, which release them.
        return _run_generation_hedged(prompt, kind, timeout, on_progress, reference_image,
                                      reference_images, on_acquired, on_account, on_queue,
                                      on_error, queued, queue_timeout)
    try:
        return _run_generation_locked(prompt, kind, timeout, account_id,
                                      on_progress, reference_image, reference_images,
                                      on_acquired=on_acquired, on_account=on_account,
                                      on_queue=on_queue, on_error=on_error,
                                      queued=queued, queue_timeout=queue_timeout)
    finally:
        GEN_LOCK.release()


def _idle_account_count() -> int:
    with ACCOUNT_POOL.cond:
        busy = set(ACCOUNT_POOL.busy_accounts)
    return sum(1 for a in store.accounts
               if a.get("enabled", True) and a.get("cookies") and a.get("id") not in busy)


def _hedge_error(errors: list[BaseException]) -> BaseException:
    """Report the failure that tells the caller the most."""
    real = [e for e in errors if not isinstance(e, MuseCancelledError)] or errors
    for kind in (MuseModelRefusalError, MuseServiceBusyError):
        for exc in real:
            if isinstance(exc, kind):
                return exc
    return real[0]


def _run_generation_hedged(prompt, kind, timeout, on_progress, reference_image, reference_images,
                           on_acquired, on_account, on_queue, on_error, queued, queue_timeout):
    """Run one video on two accounts at once; the first delivered video wins.

    The caller already holds two GEN_LOCK slots; each branch releases one.
    """
    results: "queue.Queue[tuple[int, bool, Any]]" = queue.Queue()
    stops = [threading.Event(), threading.Event()]
    once = threading.Lock()
    acquired_sent = [False]
    best_progress = [0]

    def acquired_once():
        with once:
            if acquired_sent[0]:
                return
            acquired_sent[0] = True
        _generation_callback(on_acquired)

    def progress_max(value):
        with once:
            if value <= best_progress[0]:
                return
            best_progress[0] = value
        _generation_callback(on_progress, value)

    def branch(index: int):
        try:
            res = _run_generation_locked(
                prompt, kind, timeout, None, progress_max, reference_image, reference_images,
                on_acquired=acquired_once, on_account=on_account,
                on_queue=on_queue if index == 0 else None,
                on_error=on_error, queued=queued if index == 0 else 0.0,
                queue_timeout=queue_timeout if index == 0 else VIDEO_HEDGE_LEASE_TIMEOUT,
                stop_event=stops[index])
            results.put((index, True, res))
        except BaseException as exc:  # noqa: BLE001 - reported to the waiting caller
            results.put((index, False, exc))
        finally:
            GEN_LOCK.release()

    log.warning("[Hedged Video] muse.ai overloaded in last %.0f min; running on 2 accounts in parallel (first wins)",
                VIDEO_HEDGE_WINDOW / 60)
    for index in range(2):
        threading.Thread(target=branch, args=(index,), daemon=True,
                         name=f"muse-hedge-{index}").start()
    errors: list[BaseException] = []
    for _ in range(2):
        index, ok, value = results.get()
        if ok:
            stops[1 - index].set()
            log.info("[Hedged Video] Branch %d finished first (account %s); cancelled the other branch", index + 1, value[1])
            return value
        errors.append(value)
    raise _hedge_error(errors)


def _run_generation_locked(prompt: str, kind: str, timeout: int,
                    account_id: str | None = None, on_progress=None,
                    reference_image: str | None = None,
                    reference_images: list[str] | None = None,
                    deadline=None, on_acquired=None, on_account=None,
                    on_queue=None, on_error=None, queued=0.0, queue_timeout=None,
                    stop_event: threading.Event | None = None) -> tuple[dict, str | None]:
    def cancelled() -> bool:
        return stop_event is not None and stop_event.is_set()

    if queue_timeout is None:
        queue_timeout = QUEUE_POLICY.settings()["queue_timeout"]

    def lease(**kwargs):
        nonlocal queued, deadline
        remaining = max(0.001, queue_timeout - queued) if queue_timeout else None
        t0 = time.monotonic()
        try:
            return ACCOUNT_POOL.acquire(timeout=remaining, **kwargs)
        finally:
            waited = time.monotonic() - t0
            queued += waited
            # Retry account waits also use the queue budget, never the generation budget.
            if deadline is not None:
                deadline += waited
            _generation_callback(on_queue, queued)

    prefer_lowest = kind in ("image", "video")
    cur_acc = lease(account_id=account_id, preferred_id=None, rotate=True, prefer_lowest_quota=prefer_lowest)
    if deadline is None:
        deadline = time.monotonic() + max(1, timeout)
    last_exc = None
    try:
        if on_acquired:
            on_acquired()
        # Two attempts for ordinary failures; a temporary Muse media outage
        # (MuseServiceBusyError) earns up to BUSY_RETRIES extra attempts after a pause,
        # and an account media/quota cap (MuseQuotaExhaustedError) rotates up to 2 extra accounts.
        attempt_limit, busy_used, quota_used, attempt, first_busy = 2, 0, 0, -1, None
        while True:
            attempt += 1
            busy = isinstance(last_exc, MuseServiceBusyError)
            quota_hit = isinstance(last_exc, MuseQuotaExhaustedError)
            if busy:
                first_busy = first_busy or last_exc
            if busy and busy_used < BUSY_RETRIES:
                busy_used += 1
                attempt_limit += 1
            if quota_hit and quota_used < 2:
                quota_used += 1
                attempt_limit += 1
            if attempt >= attempt_limit:
                break
            if cancelled():
                raise MuseCancelledError("Another parallel branch finished first; this branch was cancelled")
            # Preserve the original failure, including a refusal at the deadline boundary.
            if isinstance(last_exc, MuseModelRefusalError) or time.monotonic() >= deadline:
                if last_exc is not None:
                    break
                raise MuseGenerationError("Generation timeout reached (excluding queue time); stopped waiting")
            if busy:
                # Each Muse turn already retries internally for minutes; only start
                # another one when it can still finish inside the generation budget.
                if deadline - time.monotonic() < BUSY_RETRY_DELAY + BUSY_RETRY_MIN_REMAINING:
                    break
                log.warning("Muse media service temporarily unavailable; retrying in %.0fs (attempt %d)", BUSY_RETRY_DELAY, attempt + 1)
                if stop_event is not None:
                    if stop_event.wait(BUSY_RETRY_DELAY):
                        raise MuseCancelledError("Another parallel branch finished first; this branch was cancelled")
                else:
                    time.sleep(BUSY_RETRY_DELAY)
            if attempt > 0:
                old_id = cur_acc["id"] if cur_acc else None
                if old_id:
                    ACCOUNT_POOL.release(old_id)
                cur_acc = None
                try:
                    alt = lease(rotate=True, force_rotate=True, prefer_lowest_quota=prefer_lowest)
                except (MuseAuthError, MuseGenerationError):
                    raise last_exc
                cur_acc = alt
                # An outage is not tied to the account, so the same one may retry it.
                if not alt or (old_id and alt["id"] == old_id and not busy):
                    break
            _generation_callback(on_account, cur_acc["id"], attempt + 1)
            try:
                _bind_account_proxy(cur_acc)
                refreshed = _renew_and_persist(cur_acc["id"], wake_vm=True, force=(attempt > 0))
                if refreshed:
                    cur_acc = refreshed
                engine.start()
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise MuseGenerationError("Generation prep timed out before prompt was sent")
                refs = list(reference_images or [])
                engine_kwargs = {}
                if len(refs) == 1 and not reference_image:
                    reference_image = refs[0]
                elif len(refs) > 1:
                    engine_kwargs["reference_images"] = refs
                if stop_event is not None:
                    engine_kwargs["stop_event"] = stop_event
                res = engine.generate(cur_acc["cookies"], prompt, expect=kind,
                                      timeout=remaining, expires=cur_acc.get("cookies_exp"),
                                      account_id=cur_acc["id"], on_progress=on_progress,
                                      reference_image=reference_image, **engine_kwargs)
                store.mark(cur_acc["id"], True, "")
                _sync_cookies(cur_acc["id"])
                _refresh_quota_inline(cur_acc["id"])
                return res, cur_acc["id"]
            except Exception as exc:  # noqa: BLE001 - dispatched below
                if cancelled():
                    # Stopped on purpose: not an account fault and never retried.
                    raise MuseCancelledError("Another parallel branch finished first; this branch was cancelled") from exc
                if isinstance(exc, MuseServiceBusyError):
                    _note_overload()
                last_exc = _record_generation_failure(cur_acc, exc)
            if on_error:
                on_error(str(last_exc))
        # A retry that only ran out of time says less than the outage that caused it.
        if first_busy is not None and not isinstance(last_exc, (MuseServiceBusyError, MuseModelRefusalError,
                                                                 MuseAuthError)):
            raise first_busy
        raise last_exc
    finally:
        if cur_acc:
            ACCOUNT_POOL.release(cur_acc.get("id"))
        engine.close_current_page()
        _clear_account_proxy()


def _record_generation_failure(cur_acc: dict, exc: Exception) -> Exception:
    """Book one failed attempt against its account and return the error to keep."""
    if isinstance(exc, MuseAuthError):
        store.mark(cur_acc["id"], False, str(exc))
        engine.close_current_page()
        return exc
    if isinstance(exc, MuseQuotaExhaustedError):
        aid = cur_acc["id"]
        _refresh_quota_inline(aid)
        acc = store.get_account(aid)
        if acc and not store.is_account_in_cooldown(acc):
            store.set_cooldown_manual(aid, "cooldown", hours=6)
        store.mark(aid, True, f"Quota/media limit: {str(exc)[:180]}")
        log.warning("[Quota Failover] Account %s hit media/quota limit; moved to cooldown and rotating",
                    acc.get("label") if acc else aid)
        engine.close_current_page()
        return exc
    if isinstance(exc, MuseProxyError):
        store.touch_keepalive(cur_acc["id"], None, f"Proxy error: {str(exc)[:160]}")
        engine.close_current_page()
        return exc
    if isinstance(exc, MuseGenerationError):
        store.mark(cur_acc["id"], True, f"Task error: {str(exc)[:200]}")
        try:
            engine.reset_thread()
        except Exception:
            pass
        return exc
    engine.close_current_page()
    return MuseGenerationError(f"Generation failed: {exc}")


# ------------------------- -------------------------
@app.get("/healthz")
def healthz():
    return {"status": "ok", "time": int(time.time())}


@app.get("/readyz")
def readyz():
    accs = [a for a in store.list_accounts() if a.get("enabled", True)]
    return {"status": "ready" if accs else "no_account",
            "accounts": len(accs),
            "browser_running": bool(engine.proc and engine.proc.poll() is None)}


@app.get("/v1/models")
def models(_=Depends(auth)):
    return {"object": "list", "data": MODELS}


# ------------------------- -------------------------
def _image_response(req: ImageRequest, res: dict) -> dict:
    raw_items = res.get("items") or [res]
    data_out = []
    for it in raw_items:
        item = {"revised_prompt": req.prompt, "url": media_url(it["filename"]),
                "size": req.size or "auto", "kind": it["kind"], "bytes": it["size"]}
        if req.response_format == "b64_json":
            fpath = it.get("path") or os.path.join(CFG.media_dir, it["filename"])
            with open(fpath, "rb") as f:
                item["b64_json"] = base64.b64encode(f.read()).decode()
            item.pop("url", None)
        data_out.append(item)
    return {"created": int(time.time()), "data": data_out}


def _generic_upload_mime(mime: str) -> bool:
    """Internal helper."""
    return mime in ("application/octet-stream", "binary/octet-stream") or mime in (
        "image/jpg", "audio/mp3", "audio/x-wav", "audio/wave", "audio/x-m4a",
        "audio/m4a", "audio/x-flac", "audio/x-aac", "video/x-m4v")


def _prepare_reference_images(images: list[str]) -> list[str]:
    """Validate and snapshot all sources before a task is accepted."""
    prepared = []
    total_bytes = 0
    for index, image in enumerate(images):
        try:
            b64, mime = engine._normalize_image(image)
            data = base64.b64decode(b64, validate=True)
        except (RefImageSafetyError, MuseGenerationError, binascii.Error, ValueError) as exc:
            raise HTTPException(400, f"images[{index}]: {exc}") from exc
        total_bytes += len(data)
        if total_bytes > MAX_REFERENCE_TOTAL_BYTES:
            raise HTTPException(
                400, f"Total reference size exceeds {MAX_REFERENCE_TOTAL_BYTES // (1024 * 1024)} MiB limit")
        prepared.append(f"data:{mime};base64,{b64}")
    return prepared


def _queue_image(req: ImageRequest, prompt: str, reference_images: list[str],
                 idempotency_key: str | None = None):
    """Opt-in polling avoids reverse-proxy timeouts; no generation is repeated by polling."""
    if idempotency_key and len(idempotency_key) > 256:
        raise HTTPException(400, "Idempotency-Key too long")
    key_hash = hashlib.sha256(idempotency_key.encode()).hexdigest() if idempotency_key else None
    request_hash = hashlib.sha256(json.dumps(
        {"request": req.model_dump(by_alias=True), "references": reference_images},
        sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    with IMAGE_TASK_LOCK:
        tasks = list(store.tasks.values())
        if key_hash:
            for existing in tasks:
                if existing.get("image_request_key") == key_hash:
                    if existing.get("image_request_hash") != request_hash:
                        raise HTTPException(409, "Idempotency-Key reused with different request")
                    return JSONResponse(status_code=202, content={
                        "id": existing["id"], "task_id": existing["id"],
                        "object": "image.task", "status": existing["status"],
                        "progress": existing.get("progress", 0),
                        "created_at": existing["created_at"]})
        # ponytail: one Chromium worker; cap admission instead of adding a broker.
        if sum(t.get("kind") == "image" and t.get("status") in ("queued", "processing")
               for t in tasks) >= 8:
            raise HTTPException(429, "Image queue is full; retry later")
        task = store.create_task("image", req.prompt)
        tid = task["id"]
        store.update_task(tid, api_prompt=prompt, size=req.size,
                          response_format=req.response_format, progress=0, queue_elapsed=0.0,
                          image_request_key=key_hash, image_request_hash=request_hash)

    def worker():
        timing = TaskTiming(store, tid)
        def _on_acquired():
            timing.acquired()
            store.update_task(tid, progress=5)
        try:
            res, acc_id = _run_generation(
                prompt, "image", req.timeout or CFG.image_timeout,
                reference_images=reference_images,
                on_progress=lambda p: store.update_task(tid, progress=p),
                on_acquired=_on_acquired, on_account=timing.account,
                on_queue=timing.queued, on_error=timing.error)
            # Store only media metadata, not large base64 payloads or reference credentials.
            img_result = {**{k: res[k] for k in ("filename", "size", "kind")},
                          "url": media_url(res["filename"])}
            if res.get("items") and len(res["items"]) > 1:
                img_result["items"] = [
                    {"filename": it["filename"], "size": it["size"], "kind": it["kind"],
                     "url": media_url(it["filename"])}
                    for it in res["items"]
                ]
            store.update_task(tid, status="completed", progress=100, account=acc_id,
                              **timing.finish(),
                              url=media_url(res["filename"]),
                              result=img_result)
        except Exception as exc:  # noqa: BLE001
            store.update_task(tid, status="failed", error=str(exc),
                              **timing.finish())

    threading.Thread(target=worker, daemon=True).start()
    return JSONResponse(status_code=202, content={
        "id": tid, "task_id": tid, "object": "image.task", "status": "queued",
        "progress": 0, "created_at": task["created_at"]})


@app.post("/v1/images/tasks")
def create_image_task(req: ImageRequest,
                      idempotency_key: str | None = Header(default=None), _=Depends(auth)):
    refs = _prepare_reference_images(_image_references(req))
    return _queue_image(req, build_image_prompt(req, _reference_kinds(refs)), refs, idempotency_key)


@app.get("/v1/images/tasks/{task_id}")
def get_image_task(task_id: str, _=Depends(auth)):
    task = store.get_task(task_id)
    if not task or task.get("kind") != "image":
        raise HTTPException(404, "Image task not found")
    out = dict(task)
    if out.get("status") == "completed":
        req = ImageRequest(prompt=out["prompt"], size=out.get("size"),
                           response_format=out.get("response_format") or "url")
        out.update(_image_response(req, out["result"]))
    return out


@app.post("/v1/images/generations")
async def images_generations(req: ImageRequest, _=Depends(auth)):
    ref_images = await asyncio.to_thread(
        _prepare_reference_images, _image_references(req))

    prompt = build_image_prompt(req, _reference_kinds(ref_images))
    timeout = req.timeout or CFG.image_timeout
    if req.async_:
        return _queue_image(req, prompt, ref_images)
    try:
        res, _acc = await asyncio.to_thread(
            _run_generation, prompt, "image", timeout, reference_images=ref_images)
    except MuseAuthError as exc:
        raise HTTPException(401, str(exc)) from exc
    except MuseGenerationError as exc:
        raise HTTPException(502, str(exc)) from exc
    return _image_response(req, res)


@app.post("/v1/images/edits")
async def images_edits(request: Request, _=Depends(auth)):
    """Internal helper."""
    content_type = request.headers.get("content-type", "").lower()
    prompt = ""
    model = "muse-image"
    size = None
    aspect_ratio = None
    response_format = "url"
    timeout = None
    ref_image_data: list[str] = []
    async_mode = False

    if "multipart/form-data" in content_type:
        form = await request.form(
            max_files=MAX_REFERENCE_IMAGES, max_fields=20)
        async_mode = form.get("async", False)
        prompt = form.get("prompt") or ""
        model = form.get("model") or "muse-image"
        size = form.get("size")
        aspect_ratio = form.get("aspect_ratio")
        response_format = form.get("response_format") or "url"
        timeout_val = form.get("timeout")
        if timeout_val:
            try:
                timeout = int(timeout_val)
            except ValueError:
                pass
        # image video / audio / file image
        img_fields = [(name, value) for name in ("image", "image[]", "video", "audio", "file")
                      for value in form.getlist(name)]
        if len(img_fields) > MAX_REFERENCE_IMAGES:
            raise HTTPException(400, f"At most {MAX_REFERENCE_IMAGES} reference files allowed (got {len(img_fields)})")
        total_upload_bytes = 0
        mib = 1024 * 1024
        for index, (name, img_field) in enumerate(img_fields):
            if img_field and hasattr(img_field, "read"):
                ref_mime = (getattr(img_field, "content_type", "") or "").split(";", 1)[0].strip().lower()
                if ref_mime and ref_mime not in REFERENCE_MIME_EXT and not _generic_upload_mime(ref_mime):
                    raise HTTPException(400, f"{name}[{index}] unsupported file type ({ref_mime})")
                content = await img_field.read(MAX_REFERENCE_IMAGE_BYTES + 1)
                if len(content) > MAX_REFERENCE_IMAGE_BYTES:
                    raise HTTPException(400, f"{name}[{index}] exceeds {MAX_REFERENCE_IMAGE_BYTES // mib} MiB limit")
                total_upload_bytes += len(content)
                if total_upload_bytes > MAX_REFERENCE_TOTAL_BYTES:
                    raise HTTPException(400, f"Total reference size exceeds {MAX_REFERENCE_TOTAL_BYTES // mib} MiB limit")
                ref_mime = ref_mime or "application/octet-stream"
                ref_image_data.append(
                    f"data:{ref_mime};base64,{base64.b64encode(content).decode('ascii')}")
            elif isinstance(img_field, str) and img_field.strip():
                ref_image_data.append(img_field.strip())
            else:
                raise HTTPException(400, f"{name}[{index}] is not a valid reference")
    else:
        body = await request.json()
        async_mode = body.get("async", False)
        prompt = body.get("prompt") or ""
        model = body.get("model") or "muse-image"
        size = body.get("size")
        aspect_ratio = body.get("aspect_ratio")
        response_format = body.get("response_format") or "url"
        timeout = body.get("timeout")
        raw_images = body.get("images")
        if raw_images is not None and not isinstance(raw_images, list):
            raise HTTPException(400, "images must be an array")
        legacy = [body.get("reference_image"), body.get("image_url"), body.get("image")]
        ref_image_data = _reference_list(raw_images, legacy, "images", {
            name: body.get(name) for name in ("videos", "audios", "files")})

    if not prompt:
        prompt = "Generate an image based on this reference image"

    req_obj = ImageRequest(
        prompt=prompt,
        model=model,
        size=size,
        aspect_ratio=aspect_ratio,
        response_format=response_format,
        timeout=timeout,
        images=ref_image_data,
        **{"async": async_mode}
    )
    ref_image_data = await asyncio.to_thread(
        _prepare_reference_images, ref_image_data)
    full_prompt = build_image_prompt(req_obj, _reference_kinds(ref_image_data))
    gen_timeout = timeout or CFG.image_timeout
    if req_obj.async_:
        return _queue_image(req_obj, full_prompt, ref_image_data)
    try:
        res, _acc = await asyncio.to_thread(
            _run_generation, full_prompt, "image", gen_timeout,
            reference_images=ref_image_data)
    except MuseAuthError as exc:
        raise HTTPException(401, str(exc)) from exc
    except MuseGenerationError as exc:
        raise HTTPException(502, str(exc)) from exc

    return _image_response(req_obj, res)


# ------------------------- -------------------------
@app.post("/v1/videos")
@app.post("/v1/videos/generations")
async def create_video(req: VideoRequest, _=Depends(auth)):
    ref_images = await asyncio.to_thread(
        _prepare_reference_images, _video_references(req))

    prompt = build_video_prompt(req, _reference_kinds(ref_images))
    timeout = req.timeout or CFG.video_timeout
    task = store.create_task("video", req.prompt)
    store.update_task(task["id"], api_prompt=prompt, queue_elapsed=0.0)

    store.update_task(task["id"], progress=10)

    def worker():
        timing = TaskTiming(store, task["id"])
        def _on_acquired():
            timing.acquired()
            store.update_task(task["id"], progress=15)
        try:
            def prog_cb(p):
                store.update_task(task["id"], progress=p)
            res, acc_id = _run_generation(prompt, "video", timeout, on_progress=prog_cb,
                                          reference_images=ref_images, on_acquired=_on_acquired, on_account=timing.account,
                on_queue=timing.queued, on_error=timing.error)
            vurl = media_url(res["filename"])
            vid_result = {"url": vurl,
                          "filename": res["filename"],
                          "bytes": res["size"], "kind": res["kind"]}
            if res.get("items") and len(res["items"]) > 1:
                vid_result["items"] = [
                    {"url": media_url(it["filename"]),
                     "filename": it["filename"],
                     "bytes": it["size"], "kind": it["kind"]}
                    for it in res["items"]
                ]
            store.update_task(task["id"], status="completed", progress=100, account=acc_id,
                              **timing.finish(),
                              url=vurl,
                              video={"url": vurl},
                              result=vid_result)
        except Exception as exc:  # noqa: BLE001
            store.update_task(task["id"], status="failed",
                              **timing.finish(), error=str(exc))

    threading.Thread(target=worker, daemon=True).start()
    return {"id": task["id"], "task_id": task["id"], "object": "video.task", "status": "queued",
            "progress": 10, "created_at": task["created_at"]}


@app.get("/v1/videos/{task_id}")
@app.get("/v1/videos/generations/{task_id}")
def get_video(task_id: str, _=Depends(auth)):
    t = store.get_task(task_id)
    if not t:
        raise HTTPException(404, "Task not found")
    out = dict(t)
    status = out.get("status")
    if status in ("succeeded", "success", "done"):
        out["status"] = "completed"
    if out.get("status") == "completed":
        out["progress"] = 100
    elif out.get("status") == "processing":
        # Progress reports observed milestones only; Muse exposes no percentage.
        out["progress"] = max(out.get("progress", 0) or 0, 15)
    vurl = out.get("url")
    if not vurl and isinstance(out.get("result"), dict):
        vurl = out["result"].get("url")
    if vurl:
        out["url"] = vurl
        if "video" not in out:
            out["video"] = {"url": vurl}
    return out


@app.get("/v1/videos/{task_id}/content")
@app.head("/v1/videos/{task_id}/content")
def get_video_content(task_id: str, _=Depends(auth)):
    """Internal helper."""
    t = store.get_task(task_id)
    if not t:
        raise HTTPException(404, "Task not found")
    if t.get("kind") and t.get("kind") != "video":
        raise HTTPException(404, "Task is not a video task")
    result = t.get("result") if isinstance(t.get("result"), dict) else {}
    url = t.get("url") or result.get("url") or ""
    name = result.get("filename") or os.path.basename(str(url).split("?", 1)[0])
    name = os.path.basename(str(name or ""))
    if not name:
        raise HTTPException(404, "Video file is not ready yet for this task")
    path = os.path.join(CFG.media_dir, name)
    if not os.path.isfile(path):
        raise HTTPException(404, "File not found")
    return FileResponse(path, media_type="video/mp4", filename=name,
                        headers={"Cache-Control": "private, no-store"})


# ------------------------- OpenAI -------------------------
def _sse(obj: dict) -> str:
    return "data: " + json.dumps(obj, ensure_ascii=False) + "\n\n"


def _chat_chunk(cid: str, created: int, model: str, delta: dict,
                finish: str | None = None) -> dict:
    return {"id": cid, "object": "chat.completion.chunk", "created": created,
            "model": model,
            "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}


def _want_usage(stream_options) -> bool:
    """Internal helper."""
    if isinstance(stream_options, dict):
        return bool(stream_options.get("include_usage"))
    return False


_CJK_CHARS = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\uf900-\ufaff]")
_ZERO_USAGE = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}


def estimate_tokens(text: str | None) -> int:
    """Internal helper."""
    if not text:
        return 0
    cjk = len(_CJK_CHARS.findall(text))
    return cjk + -(-(len(text) - cjk) // 4)


def _chat_usage(prompt: str, completion: str) -> dict:
    """Internal helper."""
    if not CFG.estimate_usage:
        return dict(_ZERO_USAGE)
    p, c = estimate_tokens(prompt), estimate_tokens(completion)
    return {"prompt_tokens": p, "completion_tokens": c, "total_tokens": p + c}


def _usage_headers(headers: dict | None = None) -> dict:
    out = dict(headers or {})
    if CFG.estimate_usage:
        out["X-Muse2api-Usage"] = "estimated"
    return out


def _pace_text(text: str, chunk_size: int = 2, delay: float = 0.012):
    """Internal helper."""
    if not text:
        return
    if len(text) <= 3 or delay <= 0:
        yield text
        return
    for i in range(0, len(text), chunk_size):
        yield text[i:i + chunk_size]
        if i + chunk_size < len(text):
            time.sleep(delay)


_SSE_HEADERS = {
    "Cache-Control": "no-cache, no-transform",
    "X-Accel-Buffering": "no",
    "Connection": "keep-alive",
}


def _extract_last_user_attachments(messages: list[ChatMessage]) -> list[str]:
    """Yalnizca son user mesajindaki image_url / file_url / input_file eklerini cikarir."""
    last_user = None
    for m in reversed(messages or []):
        if (m.role or "").strip().lower() == "user":
            last_user = m
            break
    if not last_user or not isinstance(last_user.content, list):
        return []
    out: list[str] = []
    for item in last_user.content:
        if not isinstance(item, dict):
            continue
        t = item.get("type")
        if t in ("image_url", "file_url", "input_image", "input_file"):
            val = item.get(t) or item.get("url") or item.get("file_data")
            if isinstance(val, dict):
                val = val.get("url") or val.get("path") or val.get("file_data")
            if isinstance(val, str) and val.strip():
                out.append(val.strip())
    return out


@app.post("/v1/chat/completions")
async def chat_completions(req: ChatRequest, request: Request, response: Response = None, _=Depends(auth)):
    """Internal helper."""
    chat_attachments: list[str] = []
    for item in list(req.attachments or []) + _extract_last_user_attachments(req.messages):
        if isinstance(item, str) and item.strip() and item.strip() not in chat_attachments:
            chat_attachments.append(item.strip())

    prompt = build_chat_prompt(req.messages) or (req.prompt or "").strip()
    if not prompt and chat_attachments:
        prompt = "Analyze the attached file(s)."
    if not prompt:
        raise HTTPException(400, "messages is empty")

    # —— muse.ai ""
    # config.py tool_protocol
    tool_note = build_tools_prompt(req.tools) if CFG.tool_protocol else ""
    if tool_note:
        # agent system
        
        prompt = prompt + "\n\n" + tool_note

    model = resolve_model(req.model, default="muse-spark")
    timeout = int(req.timeout or CFG.chat_timeout)
    acc = store.pick_account(rotate=True)
    if not acc:
        raise HTTPException(400, "No runnable accounts available; import cookies in the admin panel first")

    cid = "chatcmpl-" + uuid.uuid4().hex[:24]
    created = int(time.time())
    acc_id = acc["id"]
    cookies = acc["cookies"]
    expires = acc.get("cookies_exp")

    no_pace = request.headers.get("x-muse-no-pace", "").strip().lower() in ("1", "true", "yes")
    pace = (lambda s: [s]) if no_pace else _pace_text

    dl_dir: str | None = None
    downloaded_out: list[dict] = []
    if req.download_attachments:
        dl_dir = os.path.join(CFG.data_dir, "outputs", "downloads", cid)
        os.makedirs(dl_dir, exist_ok=True)

    def _cleanup_empty_dl():
        if dl_dir and os.path.isdir(dl_dir):
            try:
                if not os.listdir(dl_dir):
                    os.rmdir(dl_dir)
            except OSError:
                pass

    def _finish_chunk(finish: str) -> dict:
        chunk = _chat_chunk(cid, created, model, {}, finish=finish)
        if downloaded_out:
            chunk["muse_files"] = list(downloaded_out)
        _cleanup_empty_dl()
        return chunk

    def tool_call_deltas(calls: list[dict]) -> list[list[dict]]:
        """Internal helper."""
        head = [{"index": i, "id": c["id"], "type": "function",
                 "function": {"name": c["function"]["name"], "arguments": ""}}
                for i, c in enumerate(calls)]
        body = [{"index": i, "function": {"arguments": c["function"]["arguments"]}}
                for i, c in enumerate(calls)]
        return [head, body]

    if req.stream:
        def sync_stream():
            try:
                # role: assistant
                yield _sse(_chat_chunk(cid, created, model, {"role": "assistant"}))

                raw_out: list[str] = []

                def _tee(gen):
                    for piece in gen:
                        if piece:
                            raw_out.append(piece)
                        yield piece

                stream_gen = _tee(safe_chat_stream(
                    cookies, prompt, expires, timeout, account_id=acc_id, heartbeat=True,
                    attachments=chat_attachments or None,
                    download_dir=dl_dir,
                    downloaded_out=downloaded_out if dl_dir else None,
                    allow_text=bool(req.allow_text_attachments),
                ))
                if not tool_note:
                    for chunk in stream_gen:
                        if not chunk:
                            yield ": ping\n\n"
                            continue
                        for piece in pace(chunk):
                            yield _sse(_chat_chunk(cid, created, model, {"content": piece}))
                    yield _sse(_finish_chunk("stop"))
                else:
                    buf, mode = "", None
                    for chunk in stream_gen:
                        if not chunk:
                            yield ": ping\n\n"
                            continue
                        if mode == "text":
                            for piece in pace(chunk):
                                yield _sse(_chat_chunk(cid, created, model, {"content": piece}))
                            continue
                        buf += chunk
                        if mode is None:
                            head = buf.lstrip()
                            if len(head) >= 2:
                                if head[0] in "{[" or head.startswith("```"):
                                    mode = "maybe_tool"
                                else:
                                    mode = "text"
                                    for piece in pace(buf):
                                        yield _sse(_chat_chunk(cid, created, model, {"content": piece}))
                                    buf = ""
                    if mode == "text":
                        yield _sse(_finish_chunk("stop"))
                    else:
                        calls, rest = parse_tool_calls(buf)
                        if calls:
                            if rest:
                                for piece in pace(rest):
                                    yield _sse(_chat_chunk(cid, created, model, {"content": piece}))
                            for piece in tool_call_deltas(calls):
                                yield _sse(_chat_chunk(cid, created, model, {"tool_calls": piece}))
                            yield _sse(_finish_chunk("tool_calls"))
                        else:
                            if buf:
                                for piece in pace(buf):
                                    yield _sse(_chat_chunk(cid, created, model, {"content": piece}))
                            yield _sse(_finish_chunk("stop"))
                if _want_usage(req.stream_options):
                    yield _sse({"id": cid, "object": "chat.completion.chunk",
                                "created": created, "model": model,
                                "choices": [],
                                "usage": _chat_usage(prompt, "".join(raw_out))})
                yield "data: [DONE]\n\n"
                store.mark(acc_id, True, "")
            except MuseAuthError as exc:
                _cleanup_empty_dl()
                store.mark(acc_id, False, str(exc))
                yield _sse({"error": {"message": str(exc), "type": "auth_error", "code": 401}})
            except MuseGenerationError as exc:
                _cleanup_empty_dl()
                store.mark(acc_id, True, f"Assistant timeout: {str(exc)[:60]}")
                try:
                    engine.reset_thread()
                except Exception:
                    pass
                yield _sse({"error": {"message": str(exc), "type": "server_error", "code": 502}})
            except Exception as exc:
                _cleanup_empty_dl()
                yield _sse({"error": {"message": f"Internal error: {exc}", "type": "server_error", "code": 500}})
        return StreamingResponse(sync_stream(), media_type="text/event-stream",
                                 headers=_usage_headers(_SSE_HEADERS))

    def run() -> str:
        return "".join(safe_chat_stream(
            cookies, prompt, expires, timeout, account_id=acc_id,
            attachments=chat_attachments or None,
            download_dir=dl_dir,
            downloaded_out=downloaded_out if dl_dir else None,
            allow_text=bool(req.allow_text_attachments),
        ))

    try:
        text = await asyncio.to_thread(run)
    except MuseAuthError as exc:
        _cleanup_empty_dl()
        raise HTTPException(401, str(exc))
    except MuseGenerationError as exc:
        _cleanup_empty_dl()
        raise HTTPException(502, str(exc))

    _cleanup_empty_dl()
    usage = _chat_usage(prompt, text)
    if response is not None:
        response.headers.update(_usage_headers())
    if tool_note:
        calls, rest = parse_tool_calls(text)
        if calls:
            res_obj = {"id": cid, "object": "chat.completion", "created": created,
                       "model": model,
                       "choices": [{"index": 0, "finish_reason": "tool_calls",
                                    "message": {"role": "assistant",
                                                "content": rest or None,
                                                "tool_calls": calls}}],
                       "usage": usage}
            if downloaded_out:
                res_obj["muse_files"] = list(downloaded_out)
            return res_obj
    res_obj = {"id": cid, "object": "chat.completion", "created": created,
               "model": model,
               "choices": [{"index": 0, "finish_reason": "stop",
                            "message": {"role": "assistant", "content": text}}],
               "usage": usage}
    if downloaded_out:
        saved_list = []
        os.makedirs(CFG.media_dir, exist_ok=True)
        for fmeta in downloaded_out:
            entry = dict(fmeta)
            src = entry.get("path", "")
            fname = os.path.basename(entry.get("name") or src)
            if src and os.path.isfile(src) and fname:
                stem, ext = os.path.splitext(fname)
                dest_name = fname
                dest_path = os.path.join(CFG.media_dir, dest_name)
                idx = 2
                while os.path.exists(dest_path) and os.path.abspath(dest_path) != os.path.abspath(src):
                    dest_name = f"{stem}_{idx}{ext}"
                    dest_path = os.path.join(CFG.media_dir, dest_name)
                    idx += 1
                try:
                    if os.path.abspath(dest_path) != os.path.abspath(src):
                        shutil.copy2(src, dest_path)
                    entry["output_path"] = dest_path
                    entry["url"] = media_url(dest_name)
                except OSError:
                    pass
            saved_list.append(entry)
        res_obj["muse_files"] = saved_list
    return res_obj


def _responses_messages(req: ResponsesRequest) -> list[ChatMessage]:
    """Internal helper."""
    msgs: list[ChatMessage] = []
    if req.instructions:
        msgs.append(ChatMessage(role="system", content=req.instructions))
    inp = req.input
    if isinstance(inp, str):
        msgs.append(ChatMessage(role="user", content=inp))
        return msgs
    if isinstance(inp, list):
        for item in inp:
            if isinstance(item, str):
                msgs.append(ChatMessage(role="user", content=item))
                continue
            if not isinstance(item, dict):
                continue
            itype = item.get("type")
            if item.get("role"):                      # message
                msgs.append(ChatMessage(role=item["role"],
                                        content=item.get("content")))
            elif itype == "input_text":
                msgs.append(ChatMessage(role="user", content=item.get("text")))
            elif itype == "function_call_output":
                msgs.append(ChatMessage(role="user", content="[Tool Execution Result]\n"
                                        + str(item.get("output") or "")))
            elif itype == "function_call":
                msgs.append(ChatMessage(role="assistant", content="[Tool Call Request] "
                                        + str(item.get("name") or "")))
    return msgs


def _sse_event(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@app.post("/v1/responses")
async def responses_api(req: ResponsesRequest, response: Response = None, _=Depends(auth)):
    """Internal helper."""
    prompt = build_chat_prompt(_responses_messages(req))
    if not prompt:
        raise HTTPException(400, "input is empty")

    model = resolve_model(req.model, default="muse-spark")
    timeout = int(req.timeout or CFG.chat_timeout)
    acc = store.pick_account(rotate=True)
    if not acc:
        raise HTTPException(400, "No runnable accounts available; import cookies in the admin panel first")

    rid = "resp_" + uuid.uuid4().hex[:24]
    mid = "msg_" + uuid.uuid4().hex[:24]
    created = int(time.time())
    acc_id, cookies, expires = acc["id"], acc["cookies"], acc.get("cookies_exp")

    def envelope(status: str, text: str = "") -> dict:
        done = status == "completed"
        u = _chat_usage(prompt, text) if done else _ZERO_USAGE
        return {"id": rid, "object": "response", "created_at": created,
                "status": status, "model": model,
                "output": [{"type": "message", "id": mid, "role": "assistant",
                            "status": "completed" if done else "in_progress",
                            "content": ([{"type": "output_text", "text": text,
                                          "annotations": []}] if text else [])}],
                "usage": {"input_tokens": u["prompt_tokens"],
                          "output_tokens": u["completion_tokens"],
                          "total_tokens": u["total_tokens"]}}

    if req.stream:
        def sync_stream():
            try:
                yield _sse_event("response.created", {
                    "type": "response.created",
                    "response": envelope("in_progress")})
                yield _sse_event("response.output_item.added", {
                    "type": "response.output_item.added", "output_index": 0,
                    "item": {"id": mid, "type": "message", "role": "assistant",
                             "status": "in_progress", "content": []}})
                yield _sse_event("response.content_part.added", {
                    "type": "response.content_part.added", "item_id": mid,
                    "output_index": 0, "content_index": 0,
                    "part": {"type": "output_text", "text": "",
                             "annotations": []}})
                full = ""
                for chunk in safe_chat_stream(cookies, prompt, expires, timeout, account_id=acc_id):
                    full += chunk
                    yield _sse_event("response.output_text.delta", {
                        "type": "response.output_text.delta", "item_id": mid,
                        "output_index": 0, "content_index": 0, "delta": chunk})
                yield _sse_event("response.output_text.done", {
                    "type": "response.output_text.done", "item_id": mid,
                    "output_index": 0, "content_index": 0, "text": full})
                yield _sse_event("response.output_item.done", {
                    "type": "response.output_item.done", "output_index": 0,
                    "item": {"id": mid, "type": "message", "role": "assistant",
                             "status": "completed",
                             "content": [{"type": "output_text", "text": full,
                                          "annotations": []}]}})
                yield _sse_event("response.completed", {
                    "type": "response.completed",
                    "response": envelope("completed", full)})
            except Exception as exc:  # noqa: BLE001
                log.warning("Responses stream failed: %s", exc)
                yield _sse_event("response.failed", {
                    "type": "response.failed",
                    "response": envelope("failed")})
        return StreamingResponse(sync_stream(), media_type="text/event-stream",
                                 headers=_usage_headers(_SSE_HEADERS))

    def run() -> str:
        return "".join(safe_chat_stream(cookies, prompt, expires, timeout, account_id=acc_id))

    try:
        text = await asyncio.to_thread(run)
    except MuseAuthError as exc:
        raise HTTPException(401, str(exc))
    except MuseGenerationError as exc:
        raise HTTPException(502, str(exc))

    if response is not None:
        response.headers.update(_usage_headers())
    return envelope("completed", text)


class AnthropicMessagesRequest(BaseModel):
    model: str = "claude-3-5-sonnet-20241022"
    messages: list[dict] = Field(default_factory=list)
    system: Any = None
    max_tokens: int | None = 4096
    stream: bool = False
    temperature: float | None = None
    tools: list[dict] | None = None


@app.post("/v1/messages")
async def anthropic_messages(req: AnthropicMessagesRequest, response: Response = None, _=Depends(auth)):
    """Internal helper."""
    system_text = ""
    if isinstance(req.system, str):
        system_text = req.system.strip()
    elif isinstance(req.system, list):
        parts = []
        for item in req.system:
            if isinstance(item, dict) and item.get("text"):
                parts.append(str(item["text"]))
            elif isinstance(item, str):
                parts.append(item)
        system_text = "\n".join(parts).strip()

    turns = []
    for m in req.messages:
        role = (m.get("role") or "").strip().lower()
        content = m.get("content")
        text = ""
        if isinstance(content, str):
            text = content
        elif isinstance(content, list):
            text_blocks = []
            for block in content:
                if isinstance(block, dict):
                    if block.get("type") == "text":
                        text_blocks.append(str(block.get("text") or ""))
                    elif block.get("type") == "tool_result":
                        content_sub = block.get("content")
                        if isinstance(content_sub, list):
                            sub_texts = [str(x.get("text") or "") for x in content_sub if isinstance(x, dict)]
                            text_blocks.append("[Tool Result]\n" + "\n".join(sub_texts))
                        else:
                            text_blocks.append("[Tool Result]\n" + str(content_sub or ""))
                    elif block.get("type") == "tool_use":
                        text_blocks.append(f"[Call Tool {block.get('name')}]: {json.dumps(block.get('input') or {}, ensure_ascii=False)}")
                elif isinstance(block, str):
                    text_blocks.append(block)
            text = "\n".join(text_blocks)
        if text.strip():
            turns.append((role, text.strip()))

    full_parts = []
    if system_text:
        full_parts.append(f"[System]\n{system_text}\n")
    for r, t in turns:
        r_name = "User" if r == "user" else "Assistant"
        full_parts.append(f"{r_name}: {t}")
    prompt = "\n\n".join(full_parts)
    if not turns or not prompt:
        raise HTTPException(400, "messages is empty")

    model = resolve_model(req.model, default="muse-spark")
    acc = store.pick_account(rotate=True)
    if not acc:
        raise HTTPException(400, "No runnable accounts available; import cookies in the admin panel first")

    msg_id = "msg_" + uuid.uuid4().hex[:24]
    acc_id, cookies, expires = acc["id"], acc["cookies"], acc.get("cookies_exp")
    timeout = int(CFG.chat_timeout)

    if req.stream:
        def sync_stream():
            try:
                start_usage = _chat_usage(prompt, "")
                yield _sse_event("message_start", {
                    "type": "message_start",
                    "message": {
                        "id": msg_id,
                        "type": "message",
                        "role": "assistant",
                        "content": [],
                        "model": model,
                        "stop_reason": None,
                        "stop_sequence": None,
                        "usage": {
                            "input_tokens": start_usage["prompt_tokens"],
                            "output_tokens": 0,
                        },
                    },
                })
                yield _sse_event("content_block_start", {
                    "type": "content_block_start",
                    "index": 0,
                    "content_block": {"type": "text", "text": ""},
                })
                raw_out: list[str] = []
                for chunk in safe_chat_stream(cookies, prompt, expires, timeout, account_id=acc_id):
                    raw_out.append(chunk)
                    for piece in _pace_text(chunk):
                        yield _sse_event("content_block_delta", {
                            "type": "content_block_delta",
                            "index": 0,
                            "delta": {"type": "text_delta", "text": piece},
                        })
                yield _sse_event("content_block_stop", {"type": "content_block_stop", "index": 0})
                final_usage = _chat_usage(prompt, "".join(raw_out))
                yield _sse_event("message_delta", {
                    "type": "message_delta",
                    "delta": {"stop_reason": "end_turn", "stop_sequence": None},
                    "usage": {"output_tokens": final_usage["completion_tokens"]},
                })
                yield _sse_event("message_stop", {"type": "message_stop"})
            except MuseAuthError as exc:
                yield _sse_event("error", {"type": "error", "error": {"type": "authentication_error", "message": str(exc)}})
            except MuseGenerationError as exc:
                yield _sse_event("error", {"type": "error", "error": {"type": "api_error", "message": str(exc)}})
            except Exception as exc:  # noqa: BLE001
                log.warning("Anthropic messages stream failed: %s", exc)
                yield _sse_event("error", {"type": "error", "error": {"type": "api_error", "message": str(exc)}})

        return StreamingResponse(
            sync_stream(),
            media_type="text/event-stream; charset=utf-8",
            headers=_usage_headers(_SSE_HEADERS),
        )

    def run() -> str:
        return "".join(safe_chat_stream(cookies, prompt, expires, timeout, account_id=acc_id))

    try:
        text = await asyncio.to_thread(run)
    except MuseAuthError as exc:
        raise HTTPException(401, str(exc))
    except MuseGenerationError as exc:
        raise HTTPException(502, str(exc))

    usage = _chat_usage(prompt, text)
    if response is not None:
        response.headers.update(_usage_headers())
    return {
        "id": msg_id,
        "type": "message",
        "role": "assistant",
        "model": model,
        "content": [{"type": "text", "text": text}],
        "stop_reason": "end_turn",
        "stop_sequence": None,
        "usage": {
            "input_tokens": usage["prompt_tokens"],
            "output_tokens": usage["completion_tokens"],
        },
    }


@app.get("/v1/media/{name}")
def get_media(name: str):
    if "/" in name or "\\" in name or ".." in name:
        raise HTTPException(400, "Invalid filename")
    p = os.path.join(CFG.media_dir, name)
    if not os.path.isfile(p):
        raise HTTPException(404, "File not found")
    return FileResponse(p)


@app.get("/admin/generation-queue")
def get_generation_queue(_=Depends(auth)):
    return QUEUE_POLICY.settings()

@app.put("/admin/generation-queue")
def save_generation_queue(req: QueueSettings, _=Depends(auth)):
    QUEUE_POLICY.save(req)
    return QUEUE_POLICY.settings()

class OutputDirUpdate(BaseModel):
    output_dir: str = ""


@app.get("/admin/output-dir")
def get_output_dir(_=Depends(auth)):
    return {
        "output_dir": CFG.media_dir,
        "custom": bool(CFG.output_dir),
        "default_dir": CFG.default_media_dir,
    }


@app.put("/admin/output-dir")
def set_output_dir(req: OutputDirUpdate, _=Depends(auth)):
    raw = (req.output_dir or "").strip()
    pref = os.path.join(CFG.data_dir, "output_dir.txt")
    if not raw:
        CFG.output_dir = ""
        try:
            if os.path.isfile(pref):
                os.remove(pref)
        except OSError:
            pass
        os.makedirs(CFG.media_dir, exist_ok=True)
        return {"ok": True, "output_dir": CFG.media_dir, "custom": False, "default_dir": CFG.default_media_dir}
    target = os.path.abspath(os.path.expanduser(raw))
    try:
        os.makedirs(target, exist_ok=True)
    except OSError as exc:
        raise HTTPException(400, f"Cannot create or access folder: {exc}") from exc
    CFG.output_dir = target
    try:
        os.makedirs(CFG.data_dir, exist_ok=True)
        with open(pref, "w", encoding="utf-8") as f:
            f.write(target)
    except OSError as exc:
        raise HTTPException(500, f"Failed to persist output folder: {exc}") from exc
    return {"ok": True, "output_dir": CFG.media_dir, "custom": True, "default_dir": CFG.default_media_dir}


@app.post("/admin/output-dir/open")
def open_output_dir(_=Depends(auth)):
    target = CFG.media_dir
    os.makedirs(target, exist_ok=True)
    try:
        if os.name == "nt":
            os.startfile(target)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", target])
        else:
            subprocess.Popen(["xdg-open", target])
    except Exception as exc:
        raise HTTPException(500, f"Failed to open folder: {exc}") from exc
    return {"ok": True, "output_dir": target}


@app.post("/admin/output-dir/browse")
def browse_output_dir(_=Depends(auth)):
    if os.name != "nt":
        raise HTTPException(400, "Native folder picker is only available on Windows; paste a path manually.")
    ps_cmd = (
        "Add-Type -AssemblyName System.Windows.Forms; "
        "$f = New-Object System.Windows.Forms.Form; $f.TopMost = $true; $f.ShowInTaskbar = $false; "
        "$d = New-Object System.Windows.Forms.FolderBrowserDialog; "
        "$d.Description = 'Select Muse2Grid output folder'; "
        f"$d.SelectedPath = '{CFG.media_dir.replace(chr(39), chr(39)*2)}'; "
        "if ($d.ShowDialog($f) -eq [System.Windows.Forms.DialogResult]::OK) { Write-Output $d.SelectedPath }"
    )
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-STA", "-Command", ps_cmd],
            capture_output=True, text=True, timeout=120,
        )
        selected = (r.stdout or "").strip()
        if not selected:
            return {"ok": True, "cancelled": True, "selected": ""}
        return {"ok": True, "cancelled": False, "selected": selected}
    except Exception as exc:
        raise HTTPException(500, f"Folder dialog failed: {exc}") from exc


@app.get("/admin/pool-policy")
def get_pool_policy(_=Depends(auth)):
    return store.get_pool_policy()

@app.put("/admin/pool-policy")
def save_pool_policy(req: PoolPolicyUpdate, _=Depends(auth)):
    return store.set_pool_policy(
        weekly_limit_pct=req.weekly_limit_pct,
        auto_check_every=req.auto_check_every,
        weekly_guard_enabled=req.weekly_guard_enabled,
    )

@app.post("/admin/accounts/{aid}/cooldown")
def update_account_cooldown(aid: str, req: CooldownAction, _=Depends(auth)):
    if req.action not in ("release", "enter"):
        raise HTTPException(400, "action 'release' veya 'enter' olmalıdır")
    acc = store.set_cooldown_manual(aid, req.action, hours=req.hours)
    if not acc:
        raise HTTPException(404, "Account not found")
    return store.public_account(acc)


@app.post("/admin/harvest/start")
def start_cookie_harvest(req: HarvestStartRequest, _=Depends(auth)):
    if HARVESTER is None:
        raise HTTPException(404, "Cookie harvester is not installed in this build")
    try:
        return HARVESTER.start(req.account_ids, skip_live=req.skip_live)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc


@app.get("/admin/harvest/status")
def get_cookie_harvest_status(_=Depends(auth)):
    if HARVESTER is None:
        return {"available": False, "running": False}
    return HARVESTER.status()


@app.post("/admin/harvest/stop")
def stop_cookie_harvest(_=Depends(auth)):
    if HARVESTER is None:
        return {"available": False, "running": False}
    return HARVESTER.stop()

@app.get("/v1/media/{name}/thumbnail")
def get_media_thumbnail(name: str):
    try:
        path = video_thumbnail(CFG.media_dir, os.path.join(CFG.data_dir, "thumbnails"), name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except FileNotFoundError:
        raise HTTPException(404, "File not found")
    except ThumbnailUnavailable:
        raise HTTPException(503, "Video thumbnail temporarily unavailable")
    return FileResponse(path, media_type="image/jpeg",
                        headers={"Cache-Control": "public, max-age=86400"})


def _clear_media_thumbnail(name: str):
    try:
        clear_thumbnail(os.path.join(CFG.data_dir, "thumbnails"), name)
    except OSError:
        log.warning("Could not remove cached thumbnail for %s", name)


# ------------------------- -------------------------
@app.get("/admin/status")
def admin_status(_=Depends(auth)):
    base = _public_base()
    return {
        "accounts": store.list_accounts(),
        "stats": store.stats(),
        "pool_policy": store.get_pool_policy(),
        "generation_queue": QUEUE_POLICY.settings(),
        "tasks": store.list_tasks(20),
        "media_count": len(os.listdir(CFG.media_dir))
        if os.path.isdir(CFG.media_dir) else 0,
        "browser_running": bool(engine.proc and engine.proc.poll() is None),
        "chat_working": bool(getattr(engine, "_last_chat_working", False)),
        "local_tools": {
            "harvester": HARVESTER is not None,
            "manual_session": MANUAL_SESSION is not None,
        },
        "chat_stage": str(getattr(engine, "_last_chat_stage", "") or ""),
        "essential_cookies": list(ESSENTIAL_COOKIES),
        "base_url": f"{base}/v1" if base else "",
        "config": {"site": CFG.site_url, "cdp_port": CFG.cdp_port,
                   "image_timeout": CFG.image_timeout,
                   "video_timeout": CFG.video_timeout,
                   "host": CFG.host, "port": CFG.port,
                   "public_base": base},
    }


# ------------------------- -------------------------
@app.get("/admin/accounts")
def list_accounts(_=Depends(auth)):
    return {
        "accounts": store.list_accounts(),
        "stats": store.stats(),
        "pool_policy": store.get_pool_policy(),
    }


@app.post("/admin/accounts")
def add_account(req: AccountRequest, _=Depends(auth)):
    proxy = req.proxy.configuration() if req.proxy else None
    added: list[dict] = []
    seen: list[dict] = []          # cookie

    if req.batch:
        for label, cookies in parse_batch(req.batch):
            existing = next(
                (a for a in store.accounts if label and (a.get("label") or "").strip().lower() == label.strip().lower()),
                None,
            )
            if existing:
                now_ts = int(time.time())
                acc = store.update_account(
                    existing["id"], cookies=cookies, cookies_exp={},
                    expiry_anchor=now_ts, ok=None, note="Cookie güncellendi",
                )
            else:
                acc = store.add_account(cookies, label)
            seen.append(cookies)
            added.append({"id": acc["id"], "label": acc["label"],
                          "cookie_count": len(cookies),
                          "expires_at": acc.get("expires_at")})

    cookies = dict(req.cookies)
    if req.cookie_header:
        cookies.update(parse_cookie_text(req.cookie_header))
    if cookies:
        lbl = (req.label or "").strip()
        existing = next(
            (a for a in store.accounts if lbl and (a.get("label") or "").strip().lower() == lbl.lower()),
            None,
        )
        if existing:
            now_ts = int(time.time())
            exp = {k: int(v) for k, v in (req.expires or {}).items() if isinstance(v, (int, float)) and int(v) > 0}
            acc = store.update_account(
                existing["id"], cookies=cookies, cookies_exp=exp,
                expiry_anchor=now_ts, ok=None, note="Cookie güncellendi",
            )
        else:
            acc = store.add_account(cookies, req.label, cookies_exp=req.expires)
        seen.append(cookies)
        added.append({"id": acc["id"], "label": acc["label"],
                      "cookie_count": len(cookies),
                      "expires_at": acc.get("expires_at")})

    if not added:
        raise HTTPException(400, "No cookies parsed; check format")

    if proxy:
        for account in added:
            store.update_account(account["id"], proxy=proxy)

    # cookie
    missing = [n for n in ESSENTIAL_COOKIES
               if not any(n in c for c in seen)]
    return {"added": added, "count": len(added),
            "essential_missing": missing,
            "warning": (f"Missing core cookies: {', '.join(missing)}; this account may not work"
                        if missing else "")}


# One short-lived receipt per account; credentials are represented only by a hash.
_PROXY_TEST_RECEIPTS: dict[str, dict] = {}
_PROXY_TEST_RECEIPT_TTL = 300


def _proxy_test_identity(proxy: dict, cookies: dict | None) -> str:
    value = json.dumps({"proxy": proxy, "cookies": cookies or {}},
                       sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(value.encode()).hexdigest()


@app.patch("/admin/accounts/{aid}")
def patch_account(aid: str, req: AccountPatch, _=Depends(auth)):
    with ACCOUNT_POOL.cond:
        existing = store.get_account(aid)
        if not existing:
            raise HTTPException(404, "Account not found")
        changes = {"label": req.label, "enabled": req.enabled}
        if req.tier in ("pool", "vip30"):
            changes["tier"] = req.tier
        if req.note is not None:
            changes["note"] = req.note
        if req.details is not None:
            merged_details = dict(existing.get("details") or {})
            merged_details.update(req.details)
            changes["details"] = merged_details
        if "proxy" in req.model_fields_set:
            if aid in ACCOUNT_POOL.busy_accounts:
                raise HTTPException(409, "Account is busy; wait before modifying proxy settings")
            proxy = req.proxy.configuration(existing.get("proxy")) if req.proxy else {}
            if proxy != (existing.get("proxy") or {}):
                changes.update(proxy=proxy, synced_at=0, last_keepalive=0,
                               checked_at=0, proxy_status={}, ok=None,
                               note="Proxy updated; please re-test")
                receipt = _PROXY_TEST_RECEIPTS.get(aid)
                if (proxy and receipt and 0 <= time.monotonic() - receipt["at"] <= _PROXY_TEST_RECEIPT_TTL
                        and receipt["identity"] == _proxy_test_identity(proxy, existing.get("cookies"))):
                    changes["proxy_status"] = dict(receipt["result"])
                    changes["note"] = "Proxy saved; browser status pending test"
                engine._last_http_renew.pop(aid, None)
            _PROXY_TEST_RECEIPTS.pop(aid, None)
        acc = store.update_account(aid, **changes)
        return store.public_account(acc)


@app.post("/admin/accounts/{aid}/proxy/test")
def test_account_proxy(aid: str, req: ProxyTestRequest | None = None, _=Depends(auth)):
    import ipaddress
    import requests
    with _account_operation(aid) as acc:
        proxy = req.proxy.configuration(acc.get("proxy")) if req is not None else _account_proxy(acc)
        if not proxy:
            raise HTTPException(400, "Enter a proxy URL or save a proxy for this account first")
        identity = _proxy_test_identity(proxy, acc.get("cookies"))
        result = {"ok": False, "proxy_configured": True, "proxy_reachable": False,
                  "exit_ip": None, "session_ok": None, "workspace_status": None}
        try:
            # Fixed HTTPS endpoint receives no Muse cookies or proxy credentials.
            with request_proxy_context(proxy) as proxy_options, requests.Session() as session:
                session.trust_env = False
                response = session.get("https://api.ipify.org?format=json",
                                       timeout=(5, 10), allow_redirects=False,
                                       **proxy_options)
            if response.status_code != 200:
                raise MuseProxyError("Proxy egress check failed; verify proxy connection or credentials")
            result["exit_ip"] = str(ipaddress.ip_address(response.json()["ip"]))
            result["proxy_reachable"] = True
            checked = engine.renew_session_http(acc.get("cookies") or {}, acc.get("cookies_exp"),
                                                wake_vm=False, proxy=proxy)
            result.update(ok=True, session_ok=True, workspace_status=checked.get("status"),
                          message="Proxy egress and Muse session verified; test generation via Account Test")
        except MuseAuthError:
            result.update(session_ok=False, message="Proxy reachable, but Muse session auth failed; re-import cookies")
        except MuseProxyError as exc:
            result["message"] = str(exc)
        except MuseSessionUnavailable as exc:
            _persist_session_cookies(aid, exc.cookies, exc.cookies_exp)
            result.update(session_ok=False, message=str(exc))
        except MuseGenerationError as exc:
            result.update(session_ok=False, message=str(exc))
        except (requests.RequestException, ValueError, KeyError, TypeError):
            result["message"] = "Proxy egress check failed; verify proxy address, auth, and network"
        recorded = {**result, "checked_at": int(time.time())}
        tested_saved = False
        with ACCOUNT_POOL.cond:
            current = store.get_account(aid)
            if current and identity == _proxy_test_identity(proxy, current.get("cookies")):
                # Unsaved routes stay only in memory; saving the exact configuration may adopt this proof.
                _PROXY_TEST_RECEIPTS[aid] = {"identity": identity, "at": time.monotonic(),
                                           "result": dict(recorded)}
                tested_saved = proxy == _account_proxy(current)
                if tested_saved:
                    store.update_account(aid, proxy_status=dict(recorded))
        result["tested_saved_proxy"] = tested_saved
        return result


@app.delete("/admin/accounts/{aid}")
def del_account(aid: str, _=Depends(auth)):
    ok = store.delete_account(aid)
    if not ok:
        raise HTTPException(404, "Account not found")
    with ACCOUNT_POOL.cond:
        _PROXY_TEST_RECEIPTS.pop(aid, None)
    return {"deleted": True, "id": aid}


@app.post("/admin/accounts/{aid}/test")
async def test_account(aid: str, _=Depends(auth)):
    """Internal helper."""
    acc = store.get_account(aid)
    if not acc:
        raise HTTPException(404, "Account not found")
    if not acc.get("cookies"):
        raise HTTPException(400, "Account has no cookies")

    label = acc.get("label") or aid

    def _probe():
        log.info("[Test] %s (%s) oturum testi başlatıldı...", label, aid)
        with GEN_LOCK, _account_operation(aid) as acc_obj:
            try:
                engine.start()
                log.info("[Test] %s: muse.ai sayfası açılıyor ve çerez doğrulanıyor...", label)
                engine.refresh(acc_obj["cookies"], acc_obj.get("cookies_exp"), account_id=aid)
                synced = _sync_cookies(aid)
                log.info("[Test] %s: oturum doğrulandı, kota okunuyor...", label)
                quota = None
                quota_error = None
                try:  # Session validity and quota readability are independent results.
                    # Once acik olan sayfada 5 sn bekleyip dogrudan Ctrl+, ile oku (cift yukleme yapma)
                    quota = engine.quick_quota_on_current_page(timeout=10.0, settle=5.0)
                    if not (quota and quota.get("found")):
                        quota = engine.quota(acc_obj["cookies"],
                                             acc_obj.get("cookies_exp"), account_id=aid)
                    else:
                        engine.close_current_page()
                    if quota.get("found"):
                        quota["checked_at"] = int(time.time())
                        store.apply_quota(aid, quota)
                    else:
                        quota_error = "Quota panel returned no valid data; cached value kept"
                        quota = None
                except Exception as exc:  # noqa: BLE001
                    quota_error = f"{type(exc).__name__}; cached quota unchanged"
                store.mark(aid, True, "Session valid" + ("; quota read failed" if quota_error else ""))
                log.info("[Test] %s: TAMAMLANDI (oturum geçerli, haftalık=%s%%)",
                         label, quota.get("weekly_used_pct") if quota else "?")
                return {"ok": True, "message": "Session valid and ready",
                        "synced": synced, "quota": quota,
                        "quota_error": quota_error}
            except MuseAuthError as exc:
                log.warning("[Test] %s: OTURUM HATASI — %s", label, str(exc)[:200])
                store.mark(aid, False, str(exc)[:200])
                return {"ok": False, "message": str(exc)[:200]}
            except Exception as exc:  # noqa: BLE001
                log.warning("[Test] %s: TEST HATASI — %s", label, str(exc)[:200])
                store.touch_keepalive(aid, None, f"Test unconfirmed (status preserved): {str(exc)[:200]}")
                return {"ok": False, "message": str(exc)[:200]}

    res = await asyncio.to_thread(_probe)
    if not res["ok"]:
        return JSONResponse(res, status_code=200)
    return res


@app.get("/admin/logs")
async def admin_logs(lines: int = 40, _=Depends(auth)):
    """Return recent meaningful server log lines for the live UI console."""
    n = max(5, min(200, int(lines or 40)))
    log_path = os.path.join(CFG.data_dir, "server.log")
    if not os.path.isfile(log_path):
        return {"lines": []}
    noise = (
        '"GET /admin/status ',
        '"GET /admin/accounts ',
        '"GET /admin/harvest/status ',
        '"GET /admin/manual/status ',
        '"GET /admin/logs',
        '"GET /admin/update/check ',
    )
    try:
        with open(log_path, "r", encoding="utf-8", errors="replace") as f:
            all_lines = f.read().splitlines()
        filtered = [ln for ln in all_lines if ln.strip() and not any(x in ln for x in noise)]
        return {"lines": filtered[-n:]}
    except Exception as exc:  # noqa: BLE001
        return {"lines": [f"[log okuma hatası] {exc}"]}


@app.get("/admin/manual/status")
async def manual_status(_=Depends(auth)):
    if MANUAL_SESSION is None:
        return {"available": False, "active": False}
    return MANUAL_SESSION.status()


@app.post("/admin/accounts/{aid}/manual/open")
async def manual_open(aid: str, _=Depends(auth)):
    if MANUAL_SESSION is None:
        raise HTTPException(404, "Manual session helper is not installed in this build")
    try:
        return await asyncio.to_thread(MANUAL_SESSION.open_session, aid)
    except ValueError as exc:
        raise HTTPException(404, str(exc))
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(500, str(exc))


@app.post("/admin/accounts/{aid}/manual/cookies")
async def manual_capture_cookies(aid: str, _=Depends(auth)):
    if MANUAL_SESSION is None:
        raise HTTPException(404, "Manual session helper is not installed in this build")
    return await asyncio.to_thread(MANUAL_SESSION.capture_cookies, aid)


@app.post("/admin/manual/close")
async def manual_close(_=Depends(auth)):
    if MANUAL_SESSION is None:
        return {"available": False, "active": False}
    return await asyncio.to_thread(MANUAL_SESSION.close)


def _open_account_in_chrome(acc: dict) -> dict:
    """Launch an isolated visible Chrome window with this account's cookies pre-loaded."""
    import socket as _sock
    import urllib.request as _ureq
    import websocket as _ws

    cookies = acc.get("cookies") or {}
    if not cookies:
        raise ValueError("This account has no cookies yet. Import cookies first.")
    chrome_bin = (CFG.chromium or "").strip()
    if chrome_bin and not os.path.isfile(chrome_bin):
        chrome_bin = shutil.which(chrome_bin) or ""
    if not chrome_bin or not os.path.isfile(chrome_bin):
        raise ValueError("Chrome/Chromium executable not found. Set MUSE2API_CHROMIUM in .env.")

    aid = acc["id"]
    prof_dir = os.path.join(CFG.data_dir, "manual_profiles", aid)
    os.makedirs(prof_dir, exist_ok=True)

    with _sock.socket(_sock.AF_INET, _sock.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    cmd = [
        chrome_bin,
        f"--user-data-dir={prof_dir}",
        f"--remote-debugging-port={port}",
        "--no-first-run",
        "--no-default-browser-check",
        "--new-window",
    ]
    px = acc.get("proxy") or {}
    if isinstance(px, dict) and px.get("mode") == "proxy" and px.get("server"):
        cmd.append(f"--proxy-server={px['server']}")
    cmd.append("about:blank")

    popen_kw: dict = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if os.name == "nt":
        popen_kw["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        popen_kw["start_new_session"] = True
    subprocess.Popen(cmd, **popen_kw)

    ws_url = ""
    deadline = time.time() + 14.0
    while time.time() < deadline:
        time.sleep(0.35)
        try:
            with _ureq.urlopen(f"http://127.0.0.1:{port}/json", timeout=2) as r:
                tabs = json.loads(r.read().decode("utf-8", "replace"))
            for t in tabs:
                if t.get("type") == "page" and t.get("webSocketDebuggerUrl"):
                    ws_url = t["webSocketDebuggerUrl"]
                    break
            if ws_url:
                break
        except Exception:
            continue

    if not ws_url:
        raise RuntimeError("Chrome launched, but could not attach CDP to inject cookies.")

    conn = _ws.create_connection(ws_url, timeout=8)
    try:
        mid = 1
        def _cdp(method: str, params: dict | None = None):
            nonlocal mid
            cid = mid
            mid += 1
            conn.send(json.dumps({"id": cid, "method": method, "params": params or {}}))
            end = time.time() + 5.0
            while time.time() < end:
                msg = json.loads(conn.recv())
                if msg.get("id") == cid:
                    return msg
            return {}

        _cdp("Network.enable")
        loaded = 0
        for name, val in cookies.items():
            if not name or val is None:
                continue
            c_params = {
                "name": str(name),
                "value": str(val),
                "url": "https://muse.ai/",
                "domain": ".muse.ai",
                "path": "/",
                "secure": True,
                "httpOnly": name in ("hatch_sess", "hatch_vml"),
            }
            _cdp("Network.setCookie", c_params)
            loaded += 1
        _cdp("Page.enable")
        _cdp("Page.navigate", {"url": "https://muse.ai/"})
    finally:
        try:
            conn.close()
        except Exception:
            pass

    return {
        "ok": True,
        "account_id": aid,
        "label": acc.get("label") or aid,
        "cookies_loaded": loaded,
    }


@app.post("/admin/accounts/{aid}/open-browser")
async def open_account_browser(aid: str, _=Depends(auth)):
    acc = next((a for a in store.accounts if a.get("id") == aid), None)
    if not acc:
        raise HTTPException(404, "Account not found")
    try:
        return await asyncio.to_thread(_open_account_in_chrome, acc)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(500, f"Failed to open Chrome: {exc}")


@app.post("/admin/accounts/{aid}/relogin")
async def relogin_account(aid: str, _=Depends(auth)):
    return await test_account(aid, _)


@app.post("/admin/accounts/{aid}/cookies")
def update_cookies(aid: str, payload: dict = Body(...), _=Depends(auth)):
    """Internal helper."""
    cookies = dict(payload.get("cookies") or {})
    if payload.get("cookie_header"):
        cookies.update(parse_cookie_text(payload["cookie_header"]))
    if not cookies:
        raise HTTPException(400, "No cookies parsed")
    exp = {k: int(v) for k, v in (payload.get("expires") or {}).items()
           if _pos(v)}
    # cookie
    
    acc = store.update_account(aid, cookies=cookies, ok=None,
                               note="Cookies updated",
                               expiry_anchor=int(time.time()),
                               cookies_exp=exp or None)
    if not acc:
        raise HTTPException(404, "Account not found")
    return {"ok": True, "id": aid, "cookie_count": len(cookies),
            "expires_at": acc.get("expires_at")}


@app.post("/admin/relogin")
def relogin(_=Depends(auth)):
    acc = store.pick_account(rotate=True)
    if not acc:
        raise HTTPException(400, "No runnable accounts")
    try:
        with GEN_LOCK, _account_operation(acc["id"]) as selected:
            engine.start()
            engine.refresh(selected["cookies"], selected.get("cookies_exp"), account_id=selected["id"])
            return {"ok": True, "account": selected["id"]}
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=502)


# ------------------------- -------------------------
@app.post("/admin/accounts/{aid}/quota")
async def query_quota(aid: str, _=Depends(auth)):
    """Internal helper."""
    acc = store.get_account(aid)
    if not acc:
        raise HTTPException(404, "Account not found")
    if not acc.get("cookies"):
        raise HTTPException(400, "Account has no cookies")

    def _probe():
        with GEN_LOCK, _account_operation(aid) as acc:
            engine.start()
            q = engine.quota(acc["cookies"], acc.get("cookies_exp"), account_id=aid)
            if not q.get("found"):
                raise MuseGenerationError("Quota panel returned no valid data; cached value kept")
            q["checked_at"] = int(time.time())
            store.apply_quota(aid, q)
            return q

    try:
        return await asyncio.to_thread(_probe)
    except HTTPException:
        raise
    except MuseAuthError as exc:
        store.mark(aid, False, str(exc)[:200])
        raise HTTPException(401, str(exc)) from exc
    except MuseGenerationError as exc:
        raise HTTPException(502, str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, f"Quota query failed: {exc}") from exc


@app.post("/admin/quota")
async def query_any_quota(_=Depends(auth)):
    """Internal helper."""
    acc = store.pick_account(rotate=True)
    if not acc:
        raise HTTPException(400, "No runnable accounts")
    return await query_quota(acc["id"], _)


# ------------------------- / API Key -------------------------
def _public_base() -> str:
    return (CFG.public_base or "").rstrip("/")


@app.get("/admin/apikey")
def get_apikey(_=Depends(auth)):
    base = _public_base()
    base_url = f"{base}/v1" if base else ""
    return {"api_key": CFG.api_key, "base_url": base_url,
            "models_url": f"{base}/v1/models" if base else "",
            "media_url": f"{base}/v1/media/{{name}}" if base else "/v1/media/{name}"}


@app.post("/admin/apikey/rotate")
def rotate_apikey(_=Depends(auth)):
    """Internal helper."""
    import secrets
    new_key = "m2a_" + secrets.token_hex(24)
    old = CFG.api_key
    CFG.api_key = new_key
    _persist_env("MUSE2API_KEY", new_key)
    return {"ok": True, "api_key": new_key, "previous": old,
            "message": "New API Key generated and active; old key revoked — update your clients"}


def _persist_env(key: str, value: str):
    """Internal helper."""
    path = os.path.join(CFG.base_dir, ".env")
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        lines = []
    found = False
    for i, ln in enumerate(lines):
        if ln.strip().startswith(key + "="):
            lines[i] = f"{key}={value}"
            found = True
    if not found:
        lines.append(f"{key}={value}")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("\n".join(lines).strip() + "\n")
    os.replace(tmp, path)


# ------------------------- Cookie -------------------------
@app.get("/admin/cookie-helper")
def cookie_helper(download: int = 0):
    """Internal helper."""
    p = os.path.join(BASE_DIR, "tools", "get_muse_cookie.py")
    if not os.path.isfile(p):
        raise HTTPException(404, "Helper script missing")
    headers = {}
    if download:
        headers["Content-Disposition"] = 'attachment; filename="get_muse_cookie.py"'
    return FileResponse(p, media_type="text/x-python", headers=headers)


@app.get("/admin/extension")
def extension_zip():
    """Internal helper."""
    src = os.path.join(BASE_DIR, "extension")
    if not os.path.isdir(src):
        raise HTTPException(404, "Extension directory missing")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for root, dirs, names in os.walk(src):
            dirs.sort()
            for name in sorted(names):
                p = os.path.join(root, name)
                relative_path = os.path.relpath(p, src).replace(os.sep, "/")
                z.write(p, f"muse2grid-extension/{relative_path}")
    buf.seek(0)
    return Response(
        content=buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition":
                 'attachment; filename="muse2grid-extension.zip"',
                 "Cache-Control": "no-store"})


@app.get("/admin/extension/files")
def extension_files():
    """Internal helper."""
    src = os.path.join(BASE_DIR, "extension")
    if not os.path.isdir(src):
        raise HTTPException(404, "Extension directory missing")
    files = []
    for root, dirs, names in os.walk(src):
        dirs.sort()
        for name in sorted(names):
            p = os.path.join(root, name)
            files.append(os.path.relpath(p, src).replace(os.sep, "/"))
    return {"files": sorted(files)}


# ------------------------- / -------------------------
@app.get("/admin/tasks")
def admin_tasks(limit: int = 50, _=Depends(auth)):
    return {"tasks": store.list_tasks(limit)}


@app.delete("/admin/tasks/{tid}")
def del_task(tid: str, _=Depends(auth)):
    if not store.delete_task(tid):
        raise HTTPException(404, "Task not found")
    return {"deleted": True}


@app.post("/admin/tasks/clear")
def clear_tasks(payload: dict = Body(default={}), _=Depends(auth)):
    return {"removed": store.clear_tasks(int(payload.get("keep") or 0))}


@app.get("/admin/media")
def admin_media(_=Depends(auth)):
    d = CFG.media_dir
    items = []
    if os.path.isdir(d):
        for name in os.listdir(d):
            p = os.path.join(d, name)
            if not os.path.isfile(p):
                continue
            ext = os.path.splitext(name)[1].lower()
            stat = os.stat(p)
            is_video = ext in VIDEO_FORMATS
            is_image = ext in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".avif", ".bmp", ".svg"}
            kind = "video" if is_video else ("image" if is_image else "file")
            item = {"name": name, "url": media_url(name), "bytes": stat.st_size,
                    "mtime": int(stat.st_mtime), "kind": kind}
            if is_video:
                from urllib.parse import quote
                item["thumbnail_url"] = f"/v1/media/{quote(name, safe='')}/thumbnail?v={source_version(stat)}"
            items.append(item)
    items.sort(key=lambda x: x["mtime"], reverse=True)
    return {"media": items, "count": len(items), "output_dir": d}


@app.post("/admin/media/delete")
def delete_media(payload: dict = Body(default={}), _=Depends(auth)):
    names = payload.get("names", [])
    if isinstance(names, str):
        names = [names]
    if not isinstance(names, list):
        raise HTTPException(400, "names must be an array of filenames")
    d = CFG.media_dir
    removed = 0
    errors = []
    for name in names:
        if not isinstance(name, str) or "/" in name or "\\" in name or ".." in name:
            errors.append(f"Invalid filename: {name}")
            continue
        p = os.path.join(d, name)
        if os.path.isfile(p):
            try:
                os.remove(p)
                _clear_media_thumbnail(name)
                removed += 1
            except OSError as e:
                errors.append(f"{name}: {str(e)}")
    return {"removed": removed, "errors": errors}


@app.delete("/admin/media/{name}")
def delete_single_media(name: str, _=Depends(auth)):
    if "/" in name or "\\" in name or ".." in name:
        raise HTTPException(400, "Invalid filename")
    p = os.path.join(CFG.media_dir, name)
    if not os.path.isfile(p):
        raise HTTPException(404, "File not found")
    try:
        os.remove(p)
        _clear_media_thumbnail(name)
        return {"status": "ok", "deleted": name}
    except OSError as e:
        raise HTTPException(500, f"Delete failed: {e}")


# ------------------------- -------------------------
def _admin_html() -> str:
    p = os.path.join(BASE_DIR, "admin.html")
    try:
        with open(p, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ("<!doctype html><meta charset=utf-8><body style='background:#0b0f19;"
                "color:#e6e8ee;font-family:system-ui;padding:40px'>"
                "<h2>muse2grid</h2><p>Admin UI file admin.html is missing.</p>"
                "<p>Endpoints ready: <code>/v1/images/generations</code>, "
                "<code>/v1/videos</code></p></body>")


@app.get("/", response_class=HTMLResponse)
def index():
    return HTMLResponse(_admin_html(), headers={"Cache-Control": "no-store, no-cache, must-revalidate", "Pragma": "no-cache"})


@app.get("/admin", response_class=HTMLResponse)
def admin_page():
    return HTMLResponse(_admin_html(), headers={"Cache-Control": "no-store, no-cache, must-revalidate", "Pragma": "no-cache"})



# ------------------------- -------------------------
KEEPALIVE_LOCK = asyncio.Lock()
KEEPALIVE_NEXT_AT: dict[str, float] = {}
KEEPALIVE_MIN_SEC = 25 * 60
KEEPALIVE_MAX_SEC = 30 * 60
KEEPALIVE_STATE = {
    "running": False,
    "last_run": None,
    "last_result": None,
    "next_run": None,
    "mode": "random_25_30m",
}


def _next_random_keepalive_ts(base_ts: float | None = None) -> float:
    """Schedule next keep-alive at a random minute and second within 25-30 minutes."""
    now_f = time.time() if base_ts is None else base_ts
    return now_f + random.uniform(KEEPALIVE_MIN_SEC, KEEPALIVE_MAX_SEC)


def _probe_account_sync(aid: str, check_quota: bool = False) -> dict:
    """Verify the upstream session through this account's saved route."""
    try:
        with _account_operation(aid) as acc:
            if not acc.get("cookies"):
                return {"ok": False, "id": aid, "label": acc.get("label", aid), "error": "Account has no valid cookies"}
            res = engine.renew_session_http(acc["cookies"], acc.get("cookies_exp"), wake_vm=True,
                                            **({"proxy": _account_proxy(acc)} if _account_proxy(acc) else {}))
            store.update_account(
                aid,
                cookies=res["cookies"],
                cookies_exp=res["cookies_exp"],
                ok=True if res.get("ok") else False,
                synced_at=int(time.time()),
            )
            vm_state = res.get("vm_state") or "RUNNING"
            store.touch_keepalive(aid, True, f"Session valid · Auto-keepalive (VM: {vm_state})")
            quota = acc.get("quota")
            if check_quota and GEN_LOCK.acquire(blocking=False):
                try:
                    engine.start()
                    quota = engine.quota(res["cookies"], res["cookies_exp"],
                                         account_id=aid)
                    if not quota.get("found"):
                        raise MuseGenerationError("Quota panel returned no valid data; cached value kept")
                    quota["checked_at"] = int(time.time())
                    store.update_account(aid, quota=quota)
                except Exception as qe:  # noqa: BLE001
                    log.warning("Failed to read quota for account %s: %s", aid, qe)
                finally:
                    GEN_LOCK.release()
            updated = store.get_account(aid) or {}
            return {
                "ok": True,
                "id": aid,
                "label": acc.get("label", aid),
                "vm_id": res.get("vm_id"),
                "vm_state": vm_state,
                "wake_ok": res.get("wake_ok"),
                "expires_at": updated.get("expires_at"),
                "quota": quota,
            }
    except HTTPException as exc:
        return {"ok": False, "id": aid, "busy": exc.status_code == 409, "error": str(exc.detail)}
    except MuseAuthError as exc:
        store.touch_keepalive(aid, False, f"Keepalive auth failed: {str(exc)[:200]}")
        return {"ok": False, "id": aid, "error": str(exc)}
    except MuseSessionUnavailable as exc:
        _persist_session_cookies(aid, exc.cookies, exc.cookies_exp)
        store.touch_keepalive(aid, None, f"Keepalive unconfirmed (status preserved): {str(exc)[:200]}")
        return {"ok": False, "id": aid, "error": str(exc), "cookies_rotated": exc.rotated}
    except Exception as exc:
        store.touch_keepalive(aid, None, f"Keepalive unconfirmed (status preserved): {str(exc)[:200]}")
        return {"ok": False, "id": aid, "error": str(exc)}


async def run_keepalive_all(force: bool = False) -> dict:
    """Internal helper."""
    async with KEEPALIVE_LOCK:
        now = int(time.time())
        KEEPALIVE_STATE["running"] = True
        KEEPALIVE_STATE["last_run"] = now
        results = []
        skipped = []

        try:
            include_disabled = getattr(CFG, "keepalive_disabled_accounts", False)
            accounts = [
                a for a in store.list_accounts()
                if a.get("cookie_count", 0) > 0 and (include_disabled or a.get("enabled", True))
            ]
            for a in accounts:
                aid = a["id"]
                label = a.get("label", aid)
                exp_at = a.get("expires_at")
                last_ka = a.get("last_keepalive") or 0

                # Soğuma süresi dolan hesabın kotasını otomatik yeniden kontrol et -> sıfırlandıysa Aktif Havuza dönsün!
                if a.get("in_cooldown") and a.get("cooldown_until") and int(a["cooldown_until"]) <= now:
                    try:
                        def _check_cd_reset(acc_id=aid):
                            with GEN_LOCK, _account_operation(acc_id) as acc_obj:
                                engine.start()
                                q = engine.quota(acc_obj["cookies"], acc_obj.get("cookies_exp"), account_id=acc_id)
                                if q.get("found"):
                                    q["checked_at"] = int(time.time())
                                    store.apply_quota(acc_id, q)
                                    return q
                                return None
                        q_res = await asyncio.to_thread(_check_cd_reset)
                        if q_res:
                            log.info("[Soğuma Kontrolü]%s: weekly_used_pct=%s", label, q_res.get("weekly_used_pct"))
                    except Exception as exc:  # noqa: BLE001
                        log.warning("[Soğuma Kontrolü]%s kontrol hatası: %s", label, exc)

                now_f = time.time()
                due_at = KEEPALIVE_NEXT_AT.get(aid)
                if due_at is None:
                    if last_ka:
                        # Stagger initial randomized 25-30m slot based on last keep-alive
                        due_at = _next_random_keepalive_ts(float(last_ka))
                    else:
                        due_at = now_f
                    KEEPALIVE_NEXT_AT[aid] = due_at

                needs_run = bool(force or not last_ka or now_f >= due_at)
                if not needs_run:
                    skipped.append({"id": aid, "label": label, "next_at": int(due_at), "reason": "Scheduled in randomized 25-30m window"})
                    continue

                log.info("[Keepalive] Running randomized renew & VM wake for %s (%s)...", label, aid)
                res = await asyncio.to_thread(_probe_account_sync, aid, False)
                next_ts = _next_random_keepalive_ts()
                KEEPALIVE_NEXT_AT[aid] = next_ts
                results.append(res)
                log.info("[Keepalive] Account %s result: ok=%s next_in=%dm%02ds",
                         label, res.get("ok"), int((next_ts - time.time()) // 60), int((next_ts - time.time()) % 60))
                await asyncio.sleep(random.uniform(0.4, 1.8))

            summary = {
                "checked_at": now,
                "refreshed_count": len(results),
                "refreshed": results,
                "skipped_count": len(skipped),
                "skipped": skipped,
            }
            KEEPALIVE_STATE["last_result"] = summary
            next_candidates = [t for t in KEEPALIVE_NEXT_AT.values() if t > time.time()]
            KEEPALIVE_STATE["next_run"] = int(min(next_candidates)) if next_candidates else int(_next_random_keepalive_ts())
            return summary
        finally:
            KEEPALIVE_STATE["running"] = False


def _warmup_browser_sync():
    """Internal helper."""
    if getattr(engine, "current_acc_id", None) and engine.page is not None:
        return
    if not GEN_LOCK.acquire(blocking=False):
        return
    acc = None
    try:
        acc = ACCOUNT_POOL.acquire(rotate=False, timeout=0.1, record_use=False)
        log.info("[Warmup] Pre-warming standby tab for %s (%s)...", acc.get("label"), acc["id"])
        _bind_account_proxy(acc)
        refreshed = _renew_and_persist(acc["id"], wake_vm=True, force=False) or acc
        engine.start()
        engine.ensure_page(refreshed["cookies"], refreshed.get("cookies_exp"), account_id=acc["id"])
        log.info("[Warmup] Account %s (%s) standby tab & WebSocket ready", acc.get("label"), acc["id"])
    except Exception as exc:  # noqa: BLE001
        log.warning("[Warmup] Warmup error: %s", exc)
    finally:
        # Warmup runs in a worker thread; do not retain its account reservation or page.
        engine.close_current_page()
        _clear_account_proxy()
        if acc:
            ACCOUNT_POOL.release(acc["id"])
        GEN_LOCK.release()


async def _keepalive_loop():
    """Per-account randomized 25-30m keep-alive scheduler (checks due accounts every 30s)."""
    log.info("[Keepalive Daemon] Started (per-account randomized 25-30 min window)")
    await asyncio.sleep(1)
    last_upd_check = 0.0
    try:
        await asyncio.to_thread(_check_update_sync, True)
        last_upd_check = time.time()
    except Exception:
        pass
    try:
        await asyncio.to_thread(_warmup_browser_sync)
    except Exception as e:  # noqa: BLE001
        log.warning("[Warmup] Error: %s", e)
    while True:
        if time.time() - last_upd_check >= 1800:
            try:
                await asyncio.to_thread(_check_update_sync, True)
                last_upd_check = time.time()
            except Exception:
                pass
        try:
            await run_keepalive_all(force=False)
        except Exception as e:  # noqa: BLE001
            log.error("[Keepalive Daemon] Poll error: %s", e)
        await asyncio.sleep(30)


@app.post("/admin/accounts/keepalive")
async def trigger_keepalive_all(force: bool = True, _=Depends(auth)):
    """Internal helper."""
    if KEEPALIVE_STATE["running"]:
        return {"status": "busy", "message": "Keepalive check already running; please wait"}
    return await run_keepalive_all(force=force)


@app.post("/admin/accounts/{aid}/keepalive")
async def trigger_keepalive_single(aid: str, _=Depends(auth)):
    """Internal helper."""
    return await asyncio.to_thread(_probe_account_sync, aid, False)


@app.get("/admin/keepalive/status")
def get_keepalive_status(_=Depends(auth)):
    """Internal helper."""
    return KEEPALIVE_STATE


# ------------------------- -------------------------
REPO_SLUG = os.environ.get("MUSE2API_REPOSITORY", "wispeldev/muse2grid")
if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", REPO_SLUG):
    raise ValueError("Invalid MUSE2API_REPOSITORY")
REPO_REF = os.environ.get("MUSE2API_REPO_REF", "main")
REPO_URL = f"https://github.com/{REPO_SLUG}"
MANAGED_DEPLOYMENT = os.environ.get("MUSE2API_MANAGED_DEPLOYMENT", "0") == "1"
TRACKED_REPO_PATHS = [
    "app.py", "engine.py", "store.py", "cdp.py", "config.py", "proxy.py",
    "generation_timing.py", "thumbnails.py", "GENERATION_QUEUE.md", "VERSION_REPORTING.md",
    "admin.html", "README.md", "version.json", "requirements.txt",
    "Dockerfile", "docker-compose.yml", ".env.example", ".gitignore",
    "LICENSE", "extension", "deploy", "tools", "web",
]
_UPDATE_CACHE: dict[str, Any] = {"ts": 0.0, "data": None}


def _read_env_key(key: str) -> str:
    val = os.environ.get(key, "").strip()
    if val:
        return val
    path = os.path.join(CFG.base_dir, ".env")
    try:
        with open(path, encoding="utf-8") as f:
            for ln in f.read().splitlines():
                s = ln.strip()
                if s.startswith(key + "="):
                    return s.split("=", 1)[1].strip()
    except OSError:
        pass
    return ""


def _read_local_version() -> dict:
    p = os.path.join(BASE_DIR, "version.json")
    try:
        with open(p, encoding="utf-8") as f:
            obj = json.load(f)
            if isinstance(obj, dict):
                return obj
    except Exception:
        pass
    return {"version": "1.5.0", "highlights": []}


def _installed_sha_file() -> str:
    return os.path.join(CFG.data_dir, ".installed_sha")


def _git(args: list[str], timeout: int = 30):
    import subprocess
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    return subprocess.run(
        ["git", "-c", f"safe.directory={BASE_DIR}", *args],
        cwd=BASE_DIR,
        capture_output=True,
        text=True,
        timeout=timeout,
        env=env,
    )


def _ensure_git_repo(token: str = ""):
    """Internal helper."""
    git_dir = os.path.join(BASE_DIR, ".git")
    remote_url = f"https://x-access-token:{token}@github.com/{REPO_SLUG}.git" if token else f"{REPO_URL}.git"
    if not os.path.isdir(git_dir):
        _git(["init", "-b", "main"])
        _git(["remote", "add", "origin", remote_url])
    else:
        _git(["remote", "set-url", "origin", remote_url])
    _git(["config", "user.name", "wispeldev"])
    _git(["config", "user.email", "wispeldev@users.noreply.github.com"])


def _check_update_sync(force: bool = False, _auto_upgrade: bool = False) -> dict:
    """A check is read-only. Report installed files and remote state separately."""
    now = time.time()
    if not force and _UPDATE_CACHE["data"] and now - _UPDATE_CACHE["ts"] < 90:
        return _UPDATE_CACHE["data"]
    import requests
    from urllib.parse import quote
    local = _read_local_version()
    local_version = str(local.get("version") or "unknown")
    local_sha = os.environ.get("MUSE2API_BUILD_SHA", "").strip()
    has_git = os.path.exists(os.path.join(BASE_DIR, ".git"))
    if not local_sha and has_git:
        result = _git(["rev-parse", "HEAD"])
        if result.returncode == 0:
            local_sha = result.stdout.strip()
    if not local_sha and os.path.isfile(_installed_sha_file()):
        with open(_installed_sha_file()) as f:
            local_sha = f.read().strip()
    local_sha = local_sha[:7]
    local_dirty = False
    if has_git:
        changed = _git(["status", "--porcelain", "--", *TRACKED_REPO_PATHS])
        local_dirty = changed.returncode == 0 and bool(changed.stdout.strip())
    remote_version, remote_sha, remote_commit, remote_msg, remote_time = "", "", "", "", ""
    commits, highlights, highlights_en, errors = [], [], [], []
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "muse2grid-updater"}
    token = _read_env_key("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        response = requests.get(
            f"https://api.github.com/repos/{REPO_SLUG}/commits",
            params={"sha": REPO_REF, "per_page": 5}, headers=headers, timeout=6)
        response.raise_for_status()
        raw_commits = response.json()
        remote_commit = raw_commits[0]["sha"] if raw_commits else ""
        for commit in raw_commits:
            info = commit.get("commit") or {}
            commits.append({"sha": commit["sha"][:7], "message": info.get("message", "").split("\n")[0],
                            "date": (info.get("committer") or {}).get("date", ""),
                            "url": commit.get("html_url") or REPO_URL})
        if commits:
            remote_sha, remote_msg, remote_time = (commits[0][k] for k in ("sha", "message", "date"))
    except Exception:
        errors.append("Failed to read remote commit")
    # Pin release notes and version to the same commit as the reported remote SHA.
    try:
        response = requests.get(
            f"https://raw.githubusercontent.com/{REPO_SLUG}/{quote(remote_commit or REPO_REF, safe='')}/version.json",
            timeout=6)
        response.raise_for_status()
        remote = response.json()
        remote_version = str(remote.get("version") or "")
        highlights = list(remote.get("highlights") or [])
        highlights_en = list(remote.get("highlights_en") or [])
    except Exception:
        errors.append("Failed to read remote version.json")
    verified = bool(local_sha and remote_sha and remote_version)
    has_update = bool((local_sha and remote_sha and local_sha != remote_sha) or
                      (remote_version and local_version != remote_version))
    data = {"repo_url": REPO_URL, "repo_ref": REPO_REF, "has_git": has_git,
            "local_version": local_version, "local_sha": local_sha,
            "remote_version": remote_version, "remote_sha": remote_sha, "remote_commit": remote_commit,
            "remote_msg": remote_msg, "remote_time": remote_time,
            "has_update": has_update, "up_to_date": (not has_update and not local_dirty) if verified else None,
            "local_dirty": local_dirty,
            "check_error": "; ".join(errors), "managed_deployment": MANAGED_DEPLOYMENT,
            "highlights": highlights, "highlights_en": highlights_en,
            "recent_commits": commits, "checked_at": int(now)}
    _UPDATE_CACHE.update(ts=now, data=data)
    return data


def _upgrade_from_github_sync() -> dict:
    """Explicit upgrades pin one verified remote commit and preserve deployment data."""
    if MANAGED_DEPLOYMENT:
        raise HTTPException(409, "Container deployment detected; rebuild image from configured repo branch to update")
    if GEN_LOCK.locked() or any(t.get("status") in ("queued", "processing") for t in store.tasks.values()):
        raise HTTPException(409, "Tasks are still queued or running; wait until finished before updating")
    import requests
    import tarfile
    target = _check_update_sync(force=True, _auto_upgrade=False).get("remote_commit", "")
    if not re.fullmatch(r"[0-9a-f]{40}", target):
        raise HTTPException(502, "Could not verify remote target commit; update aborted")
    upgraded_via = ""
    try:
        _ensure_git_repo(_read_env_key("GITHUB_TOKEN"))
        for command in (["fetch", "origin", REPO_REF],
                        ["checkout", "-f", target, "--", "."],
                        ["reset", "--mixed", target]):
            result = _git(command, timeout=45)
            result.check_returncode()
        upgraded_via = "git"
    except Exception as exc:
        log.warning("Git update incomplete; trying pinned commit archive (%s)", type(exc).__name__)
    if not upgraded_via:
        response = requests.get(f"https://codeload.github.com/{REPO_SLUG}/tar.gz/{target}", timeout=60)
        if response.status_code != 200:
            raise HTTPException(502, f"Failed to download update archive (HTTP {response.status_code})")
        with tarfile.open(fileobj=io.BytesIO(response.content), mode="r:gz") as archive:
            for member in archive.getmembers():
                parts = member.name.split("/", 1)
                if len(parts) < 2 or not parts[1]:
                    continue
                rel = parts[1].replace("\\", "/")
                if rel.startswith("/") or ".." in rel.split("/") or rel == ".env" or rel.startswith("data/") or rel.startswith(".git/"):
                    continue
                path = os.path.join(BASE_DIR, rel)
                if member.isdir():
                    os.makedirs(path, exist_ok=True)
                elif member.isfile():
                    os.makedirs(os.path.dirname(path), exist_ok=True)
                    with archive.extractfile(member) as source, open(path, "wb") as out:
                        out.write(source.read())
        upgraded_via = "tarball"
    # Record what was installed, never a newer remote HEAD observed after the download.
    with open(_installed_sha_file(), "w") as f:
        f.write(target)
    _UPDATE_CACHE["ts"] = 0.0
    status = _check_update_sync(force=True, _auto_upgrade=False)
    status["local_sha"] = target[:7]
    status["has_update"] = bool(status.get("remote_sha") and status["remote_sha"] != target[:7])
    status["up_to_date"] = not status["has_update"] if status.get("remote_sha") else None
    return {"ok": True, "via": upgraded_via, "installed_sha": target,
            "message": f"Installed version {_read_local_version().get('version')} ({target[:7]})", "status": status}


@app.get("/admin/update/check")
@app.get("/admin/repo/status")
async def admin_check_update(force: bool = False):
    """Internal helper."""
    return await asyncio.to_thread(_check_update_sync, force)


@app.post("/admin/update/upgrade")
@app.post("/admin/repo/pull")
async def admin_upgrade_now(payload: dict = Body(default={}), _=Depends(auth)):
    """Internal helper."""
    res = await asyncio.to_thread(_upgrade_from_github_sync)
    restart = payload.get("restart", True) if isinstance(payload, dict) else True
    if restart:
        def _delayed_restart():
            time.sleep(0.5)
            try:
                engine.stop()
            except Exception:
                pass
            os._exit(0)
        threading.Thread(target=_delayed_restart, daemon=True).start()
    return res


@app.post("/admin/repo/push")
async def admin_repo_push(payload: dict = Body(default={}), _=Depends(auth)):
    """Internal helper."""
    msg = (payload.get("message") or "").strip() or f"chore: sync update ({time.strftime('%Y-%m-%d %H:%M:%S')})"
    new_token = (payload.get("github_token") or "").strip()
    if new_token:
        _persist_env("GITHUB_TOKEN", new_token)
        os.environ["GITHUB_TOKEN"] = new_token
    token = new_token or _read_env_key("GITHUB_TOKEN")

    def _do_push():
        _ensure_git_repo(token)
        existing_paths = [p for p in TRACKED_REPO_PATHS if os.path.exists(os.path.join(BASE_DIR, p))]
        _git(["add", "--", *existing_paths])
        st = _git(["status", "--porcelain", "--", *existing_paths])
        committed = False
        if st.stdout.strip():
            c_res = _git(["commit", "-m", msg])
            if c_res.returncode != 0:
                raise HTTPException(500, f"Git commit failed: {c_res.stderr or c_res.stdout}")
            committed = True
        p_res = _git(["push", "origin", "HEAD:main"], timeout=60)
        if p_res.returncode != 0:
            err = (p_res.stderr or p_res.stdout or "").strip()
            raise HTTPException(500, f"Git push failed: {err[:300]}")
        _UPDATE_CACHE["ts"] = 0.0
        status = _check_update_sync(force=True)
        return {
            "ok": True,
            "committed": committed,
            "message": "Committed and pushed to GitHub repository",
            "status": status,
        }

    return await asyncio.to_thread(_do_push)


@app.on_event("startup")
async def _startup():
    for task in list(store.tasks.values()):
        if task.get("kind") in ("image", "video") and task.get("status") in ("queued", "processing"):
            store.update_task(task["id"], status="failed", error="Task interrupted by server restart; please resubmit")
    if _seed_overload_from_tasks(store.list_tasks(200)):
        log.warning("[Hedged Video] Recent overload detected; video tasks will run in hedged mode")
    if not CFG.api_key:
        import secrets
        new_key = "m2a_" + secrets.token_hex(24)
        CFG.api_key = new_key
        _persist_env("MUSE2API_KEY", new_key)
        log.info("No MUSE2API_KEY found; generated initial API key: %s", new_key)
    asyncio.create_task(_keepalive_loop())


@app.on_event("shutdown")
def _shutdown():
    bridge_shutdown()
    engine.stop()
