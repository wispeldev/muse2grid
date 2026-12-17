"""PC Bridge (Two-Way Remote Muse Connector) for Muse2Grid.

Provides:
- Streamable HTTP MCP server at POST/GET /mcp/bridge (Bearer m2g_br_... auth only)
- Strict path sandboxing (allowed_dirs + hard-blocked sensitive patterns)
- Live operator approval queue + optional PIN-protected mobile /approval page (404 when off)
- Cloudflare Quick Tunnel manager (install / start / stop) + L1 Emergency Kill Switch
- Admin management endpoints under /admin/bridge/* (protected by app.py's admin auth)
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import html
import json
import logging
import os
import platform
import re
import secrets
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import requests
from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

log = logging.getLogger("muse2grid.pc_bridge")

# ---------------------------------------------------------------------------
# Constants & Defaults
# ---------------------------------------------------------------------------

MCP_PROTOCOL_VERSION = "2025-03-26"
SUPPORTED_MCP_VERSIONS = {"2025-03-26", "2024-11-05"}

BRIDGE_TOKEN_PREFIX = "m2g_br_"
APPROVAL_COOKIE_NAME = "m2g_approval_sid"
APPROVAL_SESSION_TTL_S = 12 * 3600
APPROVAL_WAIT_TIMEOUT_S = 120
COMMAND_OUTPUT_MAX_BYTES = 32 * 1024  # 32 KB
READ_FILE_MAX_BYTES = 2 * 1024 * 1024  # 2 MB safety cap
CLOUDFLARED_WIN64_URL = (
    "https://github.com/cloudflare/cloudflared/releases/latest/download/"
    "cloudflared-windows-amd64.exe"
)
TRYCLOUDFLARE_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com", re.IGNORECASE)

VALID_TASK_STATUSES = {"pending", "in_progress", "done", "failed", "cancelled"}

HARD_BLOCKED_NAMES = {
    ".env",
    "accounts.json",
    "pc_bridge.json",
    "bridge_handoffs.json",
    "id_rsa",
    "id_rsa.pub",
    "id_ed25519",
    "id_ed25519.pub",
    "id_ecdsa",
    "id_dsa",
}
HARD_BLOCKED_EXTS = (".pem", ".key")

HANDOFF_KEY_RE = re.compile(r"[^a-zA-Z0-9._-]+")
HANDOFF_MAX_KEYS = 50
HANDOFF_MAX_SUMMARY = 20_000
HANDOFF_MAX_NEXT_STEPS = 20_000
HANDOFF_MAX_ACTIVE_FILES = 50

DEFAULT_PERMISSIONS = {
    "read_files": True,
    "write_files": False,
    "run_commands": False,
    "agent_inbox": True,
}


def _default_config() -> dict[str, Any]:
    return {
        "enabled": False,
        "allowed_dirs": [],
        "permissions": dict(DEFAULT_PERMISSIONS),
        "remote_approval_enabled": False,
        "approval_pin_hash": "",
        "tokens": [],
        "command_timeout_s": 30,
    }


# ---------------------------------------------------------------------------
# Crypto & Security Helpers
# ---------------------------------------------------------------------------


def _sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _hash_pin(pin: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt.encode("utf-8"), 100_000)
    return f"pbkdf2_sha256${salt}${dk.hex()}"


def _verify_pin(pin: str, stored_hash: str) -> bool:
    if not pin or not stored_hash:
        return False
    parts = stored_hash.split("$")
    if len(parts) != 3 or parts[0] != "pbkdf2_sha256":
        return False
    _, salt, expected_hex = parts
    dk = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt.encode("utf-8"), 100_000)
    return hmac.compare_digest(dk.hex(), expected_hex)


def _is_sensitive_name(name: str) -> bool:
    low = name.strip().lower()
    if not low:
        return False
    if low in HARD_BLOCKED_NAMES:
        return True
    if low.startswith(".env.") or low.endswith(".env"):
        return True
    if "cookie" in low:
        return True
    if low.endswith(HARD_BLOCKED_EXTS):
        return True
    return False


def _is_sensitive_path(path: Path) -> bool:
    if _is_sensitive_name(path.name):
        return True
    for part in path.parts:
        if _is_sensitive_name(part):
            return True
    return False


def _norm_for_compare(p: Path) -> str:
    s = str(p)
    if os.name == "nt":
        return os.path.normcase(os.path.normpath(s))
    return os.path.normpath(s)


def _is_within_dir(target: Path, root: Path) -> bool:
    t = _norm_for_compare(target)
    r = _norm_for_compare(root)
    try:
        return os.path.commonpath([t, r]) == r
    except ValueError:
        # Different drives on Windows
        return False


def _resolve_path_strict(raw_path: str) -> Path:
    if not raw_path or not isinstance(raw_path, str):
        raise ValueError("Path must be a non-empty string")
    return Path(raw_path).expanduser().resolve(strict=False)


def _sanitize_handoff_key(raw_key: Any) -> str:
    s = str(raw_key or "").strip()
    s = HANDOFF_KEY_RE.sub("_", s).strip("._-")
    if not s:
        return "default"
    return s[:64]


# ---------------------------------------------------------------------------
# Approval Data Model
# ---------------------------------------------------------------------------


@dataclass
class PendingApproval:
    id: str
    tool: str
    summary: str
    details: dict[str, Any]
    actor: str
    created_at: float
    expires_at: float
    event: asyncio.Event = field(default_factory=asyncio.Event)
    loop: asyncio.AbstractEventLoop | None = None
    decision: str = "pending"  # pending | approved | rejected | expired
    reason: str = ""

    def to_public(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "tool": self.tool,
            "summary": self.summary,
            "details": self.details,
            "actor": self.actor,
            "created_at": int(self.created_at),
            "expires_at": int(self.expires_at),
            "remaining_s": max(0, int(self.expires_at - time.time())),
            "decision": self.decision,
        }


# ---------------------------------------------------------------------------
# Core Bridge Manager
# ---------------------------------------------------------------------------


class PCBridgeManager:
    """Manages PC Bridge config, tokens, approvals, tasks, audit log, and cloudflared tunnel."""

    def __init__(self, cfg: Any):
        self.cfg = cfg
        self.data_dir = Path(cfg.data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.config_file = self.data_dir / "pc_bridge.json"
        self.tasks_file = self.data_dir / "bridge_tasks.json"
        self.handoffs_file = self.data_dir / "bridge_handoffs.json"
        self.audit_file = self.data_dir / "bridge_audit.jsonl"
        self.bin_dir = self.data_dir / "bin"

        self._lock = threading.RLock()
        self._config: dict[str, Any] = self._load_config()
        self._tasks: list[dict[str, Any]] = self._load_tasks()
        self._handoffs: dict[str, dict[str, Any]] = self._load_handoffs()

        # In-memory only state (cleared on restart or L1 kill switch)
        self._timed_grant_until: float = 0.0
        self._pending_approvals: dict[str, PendingApproval] = {}
        self._approval_sessions: dict[str, float] = {}
        self._pin_failures: dict[str, list[float]] = {}

        # Tunnel runtime state
        self._tunnel_lock = threading.Lock()
        self._tunnel_proc: subprocess.Popen | None = None
        self._tunnel_status: str = "stopped"  # stopped | starting | running | error
        self._tunnel_url: str = ""
        self._tunnel_error: str = ""
        self._tunnel_started_at: int | None = None
        self._tunnel_url_event = threading.Event()
        self._tunnel_recent_lines: list[str] = []

    # ---- Persistence ----

    def _atomic_write_json(self, path: Path, payload: Any) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
        os.replace(tmp, path)

    def _load_config(self) -> dict[str, Any]:
        base = _default_config()
        if not self.config_file.is_file():
            return base
        try:
            with open(self.config_file, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, dict):
                base["enabled"] = bool(raw.get("enabled", False))
                base["allowed_dirs"] = [
                    str(d) for d in (raw.get("allowed_dirs") or []) if isinstance(d, str) and d.strip()
                ]
                perms = dict(DEFAULT_PERMISSIONS)
                if isinstance(raw.get("permissions"), dict):
                    for k in DEFAULT_PERMISSIONS:
                        if k in raw["permissions"]:
                            perms[k] = bool(raw["permissions"][k])
                base["permissions"] = perms
                base["remote_approval_enabled"] = bool(raw.get("remote_approval_enabled", False))
                base["approval_pin_hash"] = str(raw.get("approval_pin_hash") or "")
                if not base["approval_pin_hash"]:
                    base["remote_approval_enabled"] = False
                tokens = raw.get("tokens")
                base["tokens"] = tokens if isinstance(tokens, list) else []
                try:
                    tmo = int(raw.get("command_timeout_s", 30))
                except (TypeError, ValueError):
                    tmo = 30
                base["command_timeout_s"] = max(5, min(120, tmo))
        except Exception as exc:
            log.warning("Failed to load %s, using safe defaults: %s", self.config_file, exc)
        return base

    def _save_config(self) -> None:
        with self._lock:
            self._atomic_write_json(self.config_file, self._config)

    def _load_tasks(self) -> list[dict[str, Any]]:
        if not self.tasks_file.is_file():
            return []
        try:
            with open(self.tasks_file, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, list):
                return [t for t in raw if isinstance(t, dict)]
        except Exception as exc:
            log.warning("Failed to load %s: %s", self.tasks_file, exc)
        return []

    def _save_tasks(self) -> None:
        with self._lock:
            self._atomic_write_json(self.tasks_file, self._tasks)

    def _load_handoffs(self) -> dict[str, dict[str, Any]]:
        if not self.handoffs_file.is_file():
            return {}
        try:
            with open(self.handoffs_file, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, dict):
                out: dict[str, dict[str, Any]] = {}
                for k, v in raw.items():
                    if isinstance(k, str) and isinstance(v, dict):
                        sk = _sanitize_handoff_key(k)
                        out[sk] = v
                return out
        except Exception as exc:
            log.warning("Failed to load %s: %s", self.handoffs_file, exc)
        return {}

    def _save_handoffs(self) -> None:
        with self._lock:
            self._atomic_write_json(self.handoffs_file, self._handoffs)

    # ---- Audit Logging ----

    def audit(
        self,
        event: str,
        status: str = "ok",
        tool: str = "",
        actor: str = "admin",
        detail: str = "",
    ) -> None:
        entry = {
            "ts": int(time.time()),
            "event": event,
            "tool": tool,
            "status": status,
            "actor": actor,
            "detail": (detail or "")[:500],
        }
        try:
            with self._lock:
                self.audit_file.parent.mkdir(parents=True, exist_ok=True)
                with open(self.audit_file, "a", encoding="utf-8") as f:
                    f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError as exc:
            log.warning("Failed to write bridge audit log: %s", exc)

    def get_audit_entries(self, limit: int = 100) -> list[dict[str, Any]]:
        limit = max(1, min(500, limit))
        if not self.audit_file.is_file():
            return []
        try:
            with self._lock:
                with open(self.audit_file, "r", encoding="utf-8") as f:
                    lines = f.readlines()
            entries: list[dict[str, Any]] = []
            for line in reversed(lines[-limit:]):
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                    if isinstance(obj, dict):
                        entries.append(obj)
                except json.JSONDecodeError:
                    continue
            return entries
        except OSError:
            return []

    # ---- Path Validation ----

    def _resolved_allowed_dirs(self) -> list[Path]:
        with self._lock:
            raw_dirs = list(self._config.get("allowed_dirs") or [])
        out: list[Path] = []
        for d in raw_dirs:
            try:
                out.append(_resolve_path_strict(d))
            except Exception:
                continue
        return out

    def validate_path(self, raw_path: str, must_exist: bool = False) -> Path:
        allowed = self._resolved_allowed_dirs()
        if not allowed:
            raise PermissionError("No allowed directories are configured in PC Bridge.")
        target = _resolve_path_strict(raw_path)
        if not any(_is_within_dir(target, root) for root in allowed):
            raise PermissionError(f"Path is outside allowed directories: {raw_path}")
        if _is_sensitive_path(target):
            raise PermissionError(f"Access to sensitive path is hard-blocked: {target.name}")
        if must_exist and not target.exists():
            raise FileNotFoundError(f"Path does not exist: {raw_path}")
        return target

    # ---- Bridge Token Auth (strictly isolated to /mcp/bridge) ----

    def authenticate_bridge_token(self, authorization: str | None) -> dict[str, Any]:
        if not authorization or not authorization.lower().startswith("bearer "):
            self.audit("auth_fail", status="denied", actor="mcp", detail="Missing Bearer token")
            raise HTTPException(401, "Missing Bearer bridge token")
        parts = authorization.split(None, 1)
        raw_token = parts[1].strip() if len(parts) > 1 else ""
        if not raw_token.startswith(BRIDGE_TOKEN_PREFIX):
            self.audit("auth_fail", status="denied", actor="mcp", detail="Invalid token prefix")
            raise HTTPException(401, "Invalid bridge token")

        candidate_hash = _sha256_hex(raw_token)
        with self._lock:
            if not self._config.get("enabled", False):
                self.audit("auth_fail", status="denied", actor="mcp", detail="PC Bridge is disabled")
                raise HTTPException(403, "PC Bridge is disabled")
            matched: dict[str, Any] | None = None
            for tok in self._config.get("tokens", []):
                stored_hash = str(tok.get("token_hash") or "")
                if stored_hash and hmac.compare_digest(candidate_hash, stored_hash):
                    matched = tok
                    break
            if not matched or matched.get("revoked"):
                self.audit("auth_fail", status="denied", actor="mcp", detail="Unknown or revoked bridge token")
                raise HTTPException(401, "Invalid or revoked bridge token")
            matched["last_used_at"] = int(time.time())
            self._save_config()
            return {
                "id": matched["id"],
                "name": matched.get("name") or matched["id"],
                "prefix": matched.get("prefix") or "",
            }

    def create_token(self, name: str) -> tuple[str, dict[str, Any]]:
        clean_name = (name or "").strip()[:80] or "Bridge Token"
        raw_token = BRIDGE_TOKEN_PREFIX + secrets.token_hex(24)
        meta = {
            "id": "tok_" + secrets.token_hex(6),
            "name": clean_name,
            "token_hash": _sha256_hex(raw_token),
            "prefix": raw_token[:14] + "...",
            "created_at": int(time.time()),
            "revoked": False,
            "last_used_at": None,
        }
        with self._lock:
            self._config.setdefault("tokens", []).append(meta)
            self._save_config()
        self.audit("token", status="ok", actor="admin", detail=f"Created token {meta['id']} ({clean_name})")
        return raw_token, self._public_token(meta)

    def revoke_token(self, token_id: str) -> bool:
        with self._lock:
            for tok in self._config.get("tokens", []):
                if tok.get("id") == token_id:
                    tok["revoked"] = True
                    self._save_config()
                    self.audit("token", status="ok", actor="admin", detail=f"Revoked token {token_id}")
                    return True
        return False

    @staticmethod
    def _public_token(tok: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": tok.get("id", ""),
            "name": tok.get("name", ""),
            "prefix": tok.get("prefix", ""),
            "created_at": tok.get("created_at"),
            "revoked": bool(tok.get("revoked", False)),
            "last_used_at": tok.get("last_used_at"),
        }

    # ---- Config & Status ----

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            cfg = self._config
            tokens_pub = [self._public_token(t) for t in cfg.get("tokens", [])]
            pending_count = sum(1 for a in self._pending_approvals.values() if a.decision == "pending")
            now = time.time()
            tg_rem = max(0, int(self._timed_grant_until - now)) if self._timed_grant_until > now else 0
            tasks_total = len(self._tasks)
            tasks_pending = sum(1 for t in self._tasks if t.get("status") in ("pending", "in_progress"))
            status_obj = {
                "enabled": bool(cfg.get("enabled", False)),
                "allowed_dirs": list(cfg.get("allowed_dirs") or []),
                "permissions": dict(cfg.get("permissions") or DEFAULT_PERMISSIONS),
                "remote_approval_enabled": bool(cfg.get("remote_approval_enabled", False)),
                "has_approval_pin": bool(cfg.get("approval_pin_hash")),
                "command_timeout_s": int(cfg.get("command_timeout_s", 30)),
                "tunnel": self.get_tunnel_info(),
                "local_mcp_url": f"http://127.0.0.1:{self.cfg.port}/mcp/bridge",
                "pending_approvals_count": pending_count,
                "timed_grant_remaining_s": tg_rem,
                "timed_grant_until": int(self._timed_grant_until) if tg_rem > 0 else 0,
                "tokens": tokens_pub,
                "tasks_count": tasks_total,
                "pending_tasks_count": tasks_pending,
                "handoffs_count": len(self._handoffs),
            }
        return status_obj

    def update_config(self, patch: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            cfg = self._config
            changes: list[str] = []

            if "enabled" in patch and patch["enabled"] is not None:
                cfg["enabled"] = bool(patch["enabled"])
                changes.append(f"enabled={cfg['enabled']}")
                if not cfg["enabled"]:
                    self._timed_grant_until = 0.0

            if "permissions" in patch and isinstance(patch["permissions"], dict):
                perms = dict(cfg.get("permissions") or DEFAULT_PERMISSIONS)
                for k in DEFAULT_PERMISSIONS:
                    if k in patch["permissions"]:
                        perms[k] = bool(patch["permissions"][k])
                cfg["permissions"] = perms
                changes.append("permissions")

            if "command_timeout_s" in patch and patch["command_timeout_s"] is not None:
                tmo = max(5, min(120, int(patch["command_timeout_s"])))
                cfg["command_timeout_s"] = tmo
                changes.append(f"command_timeout_s={tmo}")

            if "approval_pin" in patch and patch["approval_pin"] is not None:
                pin = str(patch["approval_pin"]).strip()
                if pin == "":
                    cfg["approval_pin_hash"] = ""
                    cfg["remote_approval_enabled"] = False
                    self._approval_sessions.clear()
                    changes.append("approval_pin=cleared")
                else:
                    if len(pin) < 4:
                        raise HTTPException(400, "Approval PIN must be at least 4 characters")
                    cfg["approval_pin_hash"] = _hash_pin(pin)
                    self._approval_sessions.clear()
                    changes.append("approval_pin=updated")

            if "remote_approval_enabled" in patch and patch["remote_approval_enabled"] is not None:
                want = bool(patch["remote_approval_enabled"])
                if want and not cfg.get("approval_pin_hash"):
                    raise HTTPException(400, "Set an approval PIN before enabling remote approval")
                cfg["remote_approval_enabled"] = want
                if not want:
                    self._approval_sessions.clear()
                changes.append(f"remote_approval_enabled={want}")

            if "allowed_dirs" in patch and patch["allowed_dirs"] is not None:
                normalized: list[str] = []
                for raw_d in patch["allowed_dirs"]:
                    if not isinstance(raw_d, str) or not raw_d.strip():
                        continue
                    p = _resolve_path_strict(raw_d)
                    if not p.is_dir():
                        raise HTTPException(400, f"Directory does not exist: {raw_d}")
                    s = str(p)
                    if s not in normalized:
                        normalized.append(s)
                cfg["allowed_dirs"] = normalized
                changes.append(f"allowed_dirs({len(normalized)})")

            if "add_dir" in patch and patch["add_dir"]:
                raw_d = str(patch["add_dir"]).strip()
                p = _resolve_path_strict(raw_d)
                if not p.is_dir():
                    raise HTTPException(400, f"Directory does not exist: {raw_d}")
                s = str(p)
                dirs = list(cfg.get("allowed_dirs") or [])
                if not any(_norm_for_compare(Path(x)) == _norm_for_compare(p) for x in dirs):
                    dirs.append(s)
                    cfg["allowed_dirs"] = dirs
                changes.append(f"add_dir={s}")

            if "remove_dir" in patch and patch["remove_dir"]:
                raw_d = str(patch["remove_dir"]).strip()
                target_norm = _norm_for_compare(_resolve_path_strict(raw_d))
                dirs = [
                    x for x in (cfg.get("allowed_dirs") or [])
                    if _norm_for_compare(_resolve_path_strict(x)) != target_norm and x != raw_d
                ]
                cfg["allowed_dirs"] = dirs
                changes.append(f"remove_dir={raw_d}")

            self._save_config()

        self.audit("config", status="ok", actor="admin", detail=", ".join(changes) or "noop")
        res = self.get_status()
        res["ok"] = True
        return res

    # ---- Approvals & Timed Grants ----

    def has_active_timed_grant(self) -> bool:
        with self._lock:
            return self._timed_grant_until > time.time()

    def timed_grant_remaining(self) -> int:
        with self._lock:
            rem = self._timed_grant_until - time.time()
            return max(0, int(rem)) if rem > 0 else 0

    def list_pending_approvals(self) -> list[dict[str, Any]]:
        now = time.time()
        with self._lock:
            out = []
            for item in self._pending_approvals.values():
                if item.decision == "pending" and item.expires_at > now:
                    out.append(item.to_public())
            out.sort(key=lambda x: x["created_at"])
            return out

    async def request_approval(
        self,
        tool: str,
        summary: str,
        details: dict[str, Any],
        actor: str,
        allow_timed_grant: bool = True,
    ) -> tuple[bool, str]:
        if allow_timed_grant and self.has_active_timed_grant():
            self.audit(
                "approval",
                status="approved",
                tool=tool,
                actor=actor,
                detail=f"Auto-approved via timed grant: {summary}",
            )
            return True, "timed_grant"

        now = time.time()
        req_id = "apr_" + secrets.token_hex(6)
        loop = asyncio.get_running_loop()
        item = PendingApproval(
            id=req_id,
            tool=tool,
            summary=summary,
            details=details,
            actor=actor,
            created_at=now,
            expires_at=now + APPROVAL_WAIT_TIMEOUT_S,
            event=asyncio.Event(),
            loop=loop,
        )
        with self._lock:
            self._pending_approvals[req_id] = item
        self.audit("approval", status="pending", tool=tool, actor=actor, detail=f"[{req_id}] {summary}")

        try:
            await asyncio.wait_for(item.event.wait(), timeout=APPROVAL_WAIT_TIMEOUT_S)
        except asyncio.TimeoutError:
            with self._lock:
                item.decision = "expired"
                item.reason = "Approval request timed out"
                self._pending_approvals.pop(req_id, None)
            self.audit("approval", status="expired", tool=tool, actor=actor, detail=f"[{req_id}] timed out")
            return False, "Approval request timed out after 120s"

        with self._lock:
            self._pending_approvals.pop(req_id, None)
            decision = item.decision
            reason = item.reason

        if decision == "approved":
            return True, "approved"
        return False, reason or "Approval rejected by operator"

    def decide_approval(
        self,
        req_id: str,
        decision: str,
        timed_grant_minutes: int = 0,
        actor: str = "admin",
    ) -> dict[str, Any]:
        dec = (decision or "").strip().lower()
        if dec not in ("approve", "reject"):
            raise HTTPException(400, "decision must be 'approve' or 'reject'")
        minutes = max(0, min(60, int(timed_grant_minutes or 0)))

        with self._lock:
            item = self._pending_approvals.get(req_id)
            if not item or item.decision != "pending":
                raise HTTPException(404, "Pending approval request not found or already resolved")
            if dec == "approve":
                item.decision = "approved"
                item.reason = f"Approved by {actor}"
                if minutes > 0:
                    self._timed_grant_until = max(self._timed_grant_until, time.time() + minutes * 60)
            else:
                item.decision = "rejected"
                item.reason = f"Rejected by {actor}"
            loop = item.loop
            ev = item.event

        if loop and not loop.is_closed():
            loop.call_soon_threadsafe(ev.set)
        else:
            ev.set()

        self.audit(
            "approval",
            status=item.decision,
            tool=item.tool,
            actor=actor,
            detail=f"[{req_id}] {item.decision}" + (f" (+{minutes}m grant)" if dec == "approve" and minutes > 0 else ""),
        )
        return {
            "ok": True,
            "id": req_id,
            "decision": item.decision,
            "timed_grant_remaining_s": self.timed_grant_remaining(),
        }

    def reject_all_pending(self, reason: str = "L1 kill switch activated") -> int:
        count = 0
        to_wake: list[tuple[asyncio.AbstractEventLoop | None, asyncio.Event]] = []
        with self._lock:
            for item in list(self._pending_approvals.values()):
                if item.decision == "pending":
                    item.decision = "rejected"
                    item.reason = reason
                    to_wake.append((item.loop, item.event))
                    count += 1
            self._pending_approvals.clear()
        for loop, ev in to_wake:
            if loop and not loop.is_closed():
                loop.call_soon_threadsafe(ev.set)
            else:
                ev.set()
        return count

    # ---- Mobile /approval Sessions ----

    def is_remote_approval_ready(self) -> bool:
        with self._lock:
            return bool(self._config.get("remote_approval_enabled")) and bool(self._config.get("approval_pin_hash"))

    def login_approval_pin(self, pin: str, client_ip: str) -> str:
        now = time.time()
        with self._lock:
            fails = [ts for ts in self._pin_failures.get(client_ip, []) if now - ts < 60]
            self._pin_failures[client_ip] = fails
            if len(fails) >= 5:
                self.audit("approval_login", status="denied", actor=client_ip, detail="PIN rate limit exceeded")
                raise HTTPException(429, "Too many failed PIN attempts; try again in 60 seconds")
            stored_hash = self._config.get("approval_pin_hash") or ""

        if not _verify_pin(pin, stored_hash):
            with self._lock:
                self._pin_failures.setdefault(client_ip, []).append(now)
            self.audit("approval_login", status="denied", actor=client_ip, detail="Invalid PIN")
            raise HTTPException(401, "Invalid PIN")

        sid = secrets.token_urlsafe(32)
        with self._lock:
            self._pin_failures.pop(client_ip, None)
            self._approval_sessions[sid] = now + APPROVAL_SESSION_TTL_S
        self.audit("approval_login", status="ok", actor=client_ip, detail="Mobile approval login")
        return sid

    def verify_approval_session(self, sid: str | None) -> bool:
        if not sid:
            return False
        now = time.time()
        with self._lock:
            exp = self._approval_sessions.get(sid)
            if not exp or exp < now:
                self._approval_sessions.pop(sid, None)
                return False
            return True

    def logout_approval_session(self, sid: str | None) -> None:
        if not sid:
            return
        with self._lock:
            self._approval_sessions.pop(sid, None)

    # ---- Agent Tasks Inbox ----

    def create_task(
        self,
        title: str,
        instructions: str,
        target_agent: str = "antigravity",
        workspace_dir: str = "",
        requested_by: str = "mcp",
    ) -> dict[str, Any]:
        now = int(time.time())
        task = {
            "id": "tsk_" + secrets.token_hex(6),
            "title": title.strip()[:200],
            "instructions": instructions.strip()[:20000],
            "target_agent": (target_agent or "antigravity").strip()[:60],
            "workspace_dir": workspace_dir,
            "status": "pending",
            "result": "",
            "diff_summary": "",
            "created_at": now,
            "updated_at": now,
            "requested_by": requested_by,
        }
        with self._lock:
            self._tasks.insert(0, task)
            # Keep last 200 tasks
            if len(self._tasks) > 200:
                self._tasks = self._tasks[:200]
            self._save_tasks()
        return dict(task)

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        with self._lock:
            for t in self._tasks:
                if t.get("id") == task_id:
                    return dict(t)
        return None

    def list_tasks(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(t) for t in self._tasks]

    def update_task(self, task_id: str, patch: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            for t in self._tasks:
                if t.get("id") == task_id:
                    if "status" in patch and patch["status"] is not None:
                        st = str(patch["status"]).strip().lower()
                        if st not in VALID_TASK_STATUSES:
                            raise HTTPException(
                                400, f"Invalid status; must be one of {sorted(VALID_TASK_STATUSES)}"
                            )
                        t["status"] = st
                    if "result" in patch and patch["result"] is not None:
                        t["result"] = str(patch["result"])[:50000]
                    if "diff_summary" in patch and patch["diff_summary"] is not None:
                        t["diff_summary"] = str(patch["diff_summary"])[:20000]
                    t["updated_at"] = int(time.time())
                    self._save_tasks()
                    self.audit("task", status="ok", actor="admin", detail=f"Updated {task_id} -> {t['status']}")
                    return dict(t)
        raise HTTPException(404, f"Task not found: {task_id}")

    # ---- Cross-Account Session Handoff ----

    def save_handoff(
        self,
        project_key: str = "default",
        summary: str = "",
        next_steps: str = "",
        active_files: Any = None,
        saved_by: str = "mcp",
    ) -> dict[str, Any]:
        key = _sanitize_handoff_key(project_key)
        clean_files: list[str] = []
        if isinstance(active_files, (list, tuple)):
            for item in active_files:
                if len(clean_files) >= HANDOFF_MAX_ACTIVE_FILES:
                    break
                s = str(item or "").strip()
                if s:
                    clean_files.append(s[:300])
        elif isinstance(active_files, str) and active_files.strip():
            clean_files.append(active_files.strip()[:300])

        snapshot = {
            "project_key": key,
            "summary": str(summary or "").strip()[:HANDOFF_MAX_SUMMARY],
            "next_steps": str(next_steps or "").strip()[:HANDOFF_MAX_NEXT_STEPS],
            "active_files": clean_files,
            "updated_at": int(time.time()),
            "saved_by": str(saved_by or "mcp").strip()[:80],
        }
        with self._lock:
            self._handoffs[key] = snapshot
            if len(self._handoffs) > HANDOFF_MAX_KEYS:
                oldest = sorted(
                    ((k, v.get("updated_at", 0)) for k, v in self._handoffs.items() if k != key),
                    key=lambda kv: kv[1],
                )
                while len(self._handoffs) > HANDOFF_MAX_KEYS and oldest:
                    evict_k, _ = oldest.pop(0)
                    self._handoffs.pop(evict_k, None)
            self._save_handoffs()
        return dict(snapshot)

    def load_handoff(self, project_key: str = "default") -> dict[str, Any]:
        raw = str(project_key or "").strip()
        with self._lock:
            available_keys = sorted(self._handoffs.keys())
            if raw == "*":
                items = [dict(self._handoffs[k]) for k in available_keys]
                return {
                    "found": False,
                    "listing": True,
                    "available_keys": available_keys,
                    "handoffs": items,
                }
            key = _sanitize_handoff_key(raw)
            snap = self._handoffs.get(key)
            if snap is not None:
                return {"found": True, **dict(snap)}
            return {
                "found": False,
                "project_key": key,
                "available_keys": available_keys,
                "message": f"No handoff snapshot found for '{key}'.",
            }

    def list_handoffs(self) -> list[dict[str, Any]]:
        with self._lock:
            items = [dict(v) for v in self._handoffs.values()]
        items.sort(key=lambda x: x.get("updated_at", 0), reverse=True)
        return items

    def delete_handoff(self, project_key: str) -> bool:
        key = _sanitize_handoff_key(project_key)
        with self._lock:
            removed = self._handoffs.pop(project_key, None) or self._handoffs.pop(key, None)
            if removed is not None:
                self._save_handoffs()
                self.audit("handoff", status="ok", actor="admin", detail=f"Deleted handoff '{key}'")
                return True
        return False

    # ---- Cloudflare Quick Tunnel Manager ----

    def find_cloudflared(self) -> str:
        exe_name = "cloudflared.exe" if os.name == "nt" else "cloudflared"
        local_bin = self.bin_dir / exe_name
        if local_bin.is_file():
            return str(local_bin)
        found = shutil.which("cloudflared")
        if found:
            return found
        return ""

    def get_tunnel_info(self) -> dict[str, Any]:
        cf_path = self.find_cloudflared()
        with self._tunnel_lock:
            # Reap if process exited unexpectedly
            if self._tunnel_proc is not None and self._tunnel_proc.poll() is not None:
                rc = self._tunnel_proc.returncode
                self._tunnel_proc = None
                if self._tunnel_status in ("running", "starting"):
                    self._tunnel_status = "error" if rc != 0 else "stopped"
                    if rc != 0 and not self._tunnel_error:
                        self._tunnel_error = f"cloudflared exited with code {rc}"
                    self._tunnel_url = ""
            url = self._tunnel_url
            return {
                "status": self._tunnel_status,
                "url": url,
                "mcp_url": f"{url}/mcp/bridge" if url else "",
                "approval_url": f"{url}/approval" if url else "",
                "error": self._tunnel_error,
                "started_at": self._tunnel_started_at,
                "cloudflared_available": bool(cf_path),
                "cloudflared_path": cf_path,
            }

    def install_cloudflared_sync(self) -> dict[str, Any]:
        existing = self.find_cloudflared()
        if existing:
            return {"ok": True, "already_installed": True, "path": existing}

        is_win = os.name == "nt"
        arch = platform.machine().lower()
        if not (is_win and arch in ("amd64", "x86_64")):
            raise HTTPException(
                400,
                f"Automatic cloudflared download is only supported on Windows x64 (detected {platform.system()}/{arch}). "
                "Please install cloudflared manually and ensure it is on your PATH.",
            )

        self.bin_dir.mkdir(parents=True, exist_ok=True)
        dest = self.bin_dir / "cloudflared.exe"
        tmp = self.bin_dir / "cloudflared.exe.tmp"
        try:
            with requests.get(CLOUDFLARED_WIN64_URL, stream=True, timeout=60) as resp:
                resp.raise_for_status()
                total = 0
                with open(tmp, "wb") as f:
                    for chunk in resp.iter_content(chunk_size=128 * 1024):
                        if chunk:
                            f.write(chunk)
                            total += len(chunk)
            os.replace(tmp, dest)
            self.audit("tunnel", status="ok", actor="admin", detail=f"Installed cloudflared ({total} bytes)")
            return {"ok": True, "already_installed": False, "path": str(dest), "size_bytes": total}
        except Exception as exc:
            try:
                if tmp.exists():
                    tmp.unlink()
            except OSError:
                pass
            self.audit("tunnel", status="error", actor="admin", detail=f"cloudflared install failed: {exc}")
            raise HTTPException(502, f"Failed to download cloudflared: {exc}")

    def _tunnel_reader_thread(self, proc: subprocess.Popen) -> None:
        try:
            assert proc.stdout is not None
            for raw_line in iter(proc.stdout.readline, ""):
                if not raw_line:
                    break
                line = raw_line.strip()
                if not line:
                    continue
                with self._tunnel_lock:
                    self._tunnel_recent_lines.append(line)
                    if len(self._tunnel_recent_lines) > 30:
                        self._tunnel_recent_lines = self._tunnel_recent_lines[-30:]
                    m = TRYCLOUDFLARE_RE.search(line)
                    if m and not self._tunnel_url:
                        self._tunnel_url = m.group(0).rstrip("/")
                        self._tunnel_status = "running"
                        self._tunnel_error = ""
                        self._tunnel_started_at = int(time.time())
                        self._tunnel_url_event.set()
        except Exception as exc:
            log.debug("cloudflared reader thread ended: %s", exc)
        finally:
            self._tunnel_url_event.set()

    def start_tunnel_sync(self) -> dict[str, Any]:
        cf_bin = self.find_cloudflared()
        if not cf_bin:
            raise HTTPException(400, "cloudflared not found. Click Install cloudflared first.")

        with self._tunnel_lock:
            if self._tunnel_proc is not None and self._tunnel_proc.poll() is None and self._tunnel_url:
                info = self.get_tunnel_info()
                return {"ok": True, **info}

        # Clean up any stale process before starting
        self.stop_tunnel_sync(silent=True)

        target_url = f"http://127.0.0.1:{self.cfg.port}"
        cmd = [cf_bin, "tunnel", "--url", target_url, "--no-autoupdate"]
        kwargs: dict[str, Any] = {
            "stdout": subprocess.PIPE,
            "stderr": subprocess.STDOUT,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
            "bufsize": 1,
        }
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

        with self._tunnel_lock:
            self._tunnel_url = ""
            self._tunnel_error = ""
            self._tunnel_status = "starting"
            self._tunnel_started_at = None
            self._tunnel_recent_lines = []
            self._tunnel_url_event.clear()
            try:
                proc = subprocess.Popen(cmd, **kwargs)
            except Exception as exc:
                self._tunnel_status = "error"
                self._tunnel_error = str(exc)
                self.audit("tunnel", status="error", actor="admin", detail=f"Failed to launch cloudflared: {exc}")
                raise HTTPException(500, f"Failed to start cloudflared: {exc}")
            self._tunnel_proc = proc

        t = threading.Thread(target=self._tunnel_reader_thread, args=(proc,), daemon=True)
        t.start()

        # Wait up to 15s for trycloudflare URL
        self._tunnel_url_event.wait(timeout=15.0)

        with self._tunnel_lock:
            if self._tunnel_url:
                url = self._tunnel_url
                self.audit("tunnel", status="ok", actor="admin", detail=f"Tunnel started: {url}")
                return {"ok": True, **self.get_tunnel_info()}
            snippet = " | ".join(self._tunnel_recent_lines[-4:])
            self._tunnel_error = snippet or "Timed out waiting for trycloudflare.com URL (15s)"
            err_msg = self._tunnel_error

        self.stop_tunnel_sync(silent=True)
        with self._tunnel_lock:
            self._tunnel_status = "error"
            self._tunnel_error = err_msg
        self.audit("tunnel", status="error", actor="admin", detail=err_msg)
        raise HTTPException(504, f"Cloudflare tunnel failed to start: {err_msg}")

    def stop_tunnel_sync(self, silent: bool = False) -> dict[str, Any]:
        with self._tunnel_lock:
            proc = self._tunnel_proc
            self._tunnel_proc = None
            self._tunnel_url = ""
            self._tunnel_started_at = None
            self._tunnel_status = "stopped"
            self._tunnel_error = ""
            self._tunnel_url_event.set()

        if proc is not None:
            try:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=3.0)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait(timeout=2.0)
            except Exception as exc:
                log.warning("Error stopping cloudflared: %s", exc)

        if not silent:
            self.audit("tunnel", status="ok", actor="admin", detail="Tunnel stopped")
        return {"ok": True, "status": "stopped"}

    # ---- L1 Emergency Kill Switch ----

    def emergency_kill(self, actor: str = "admin") -> dict[str, Any]:
        self.stop_tunnel_sync(silent=True)
        with self._lock:
            self._config["enabled"] = False
            self._timed_grant_until = 0.0
            self._approval_sessions.clear()
            self._save_config()
        rejected = self.reject_all_pending(reason=f"L1 kill switch activated by {actor}")
        self.audit(
            "kill_switch",
            status="ok",
            actor=actor,
            detail=f"L1 Kill Switch: bridge disabled, tunnel stopped, {rejected} pending approvals rejected",
        )
        return {
            "ok": True,
            "enabled": False,
            "tunnel_status": "stopped",
            "rejected_approvals": rejected,
        }

    def shutdown(self) -> None:
        self.stop_tunnel_sync(silent=True)
        self.reject_all_pending(reason="Server shutting down")

    # ---- MCP Tool Execution ----

    def mcp_tools_schema(self) -> list[dict[str, Any]]:
        return [
            {
                "name": "list_allowed_dirs",
                "description": "List the local PC directories currently permitted by the PC Bridge.",
                "inputSchema": {
                    "type": "object",
                    "properties": {},
                    "additionalProperties": False,
                },
            },
            {
                "name": "list_files",
                "description": "List files and directories inside an allowed directory matching a glob pattern.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "Directory path inside allowed_dirs"},
                        "glob": {"type": "string", "default": "*", "description": "Glob pattern (e.g. '*', '**/*.py')"},
                        "max_results": {"type": "integer", "default": 100, "minimum": 1, "maximum": 500},
                    },
                    "required": ["path"],
                },
            },
            {
                "name": "read_file",
                "description": "Read a slice of lines from a text file inside an allowed directory.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "File path inside allowed_dirs"},
                        "start_line": {"type": "integer", "default": 1, "minimum": 1},
                        "max_lines": {"type": "integer", "default": 200, "minimum": 1, "maximum": 1000},
                    },
                    "required": ["path"],
                },
            },
            {
                "name": "write_file",
                "description": "Write UTF-8 text content to a file inside an allowed directory. Requires write_files permission and live operator approval (or active timed grant).",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "Destination file path inside allowed_dirs"},
                        "content": {"type": "string", "description": "Full UTF-8 text content to write"},
                    },
                    "required": ["path", "content"],
                },
            },
            {
                "name": "run_command",
                "description": "Execute a shell command inside an allowed working directory. Requires run_commands permission and live operator approval (or active timed grant). Output is capped at 32 KB.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "cwd": {"type": "string", "description": "Working directory inside allowed_dirs"},
                        "command": {"type": "string", "description": "Shell command to execute"},
                        "timeout": {"type": "integer", "default": 30, "minimum": 1, "maximum": 120},
                    },
                    "required": ["cwd", "command"],
                },
            },
            {
                "name": "dispatch_agent_task",
                "description": "Send a structured task to the local agent inbox (saved in data/bridge_tasks.json). Requires agent_inbox permission and live operator approval.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "title": {"type": "string", "description": "Short task title"},
                        "instructions": {"type": "string", "description": "Detailed task instructions"},
                        "target_agent": {"type": "string", "default": "antigravity"},
                        "workspace_dir": {"type": "string", "default": ""},
                    },
                    "required": ["title", "instructions"],
                },
            },
            {
                "name": "get_agent_task",
                "description": "Get the current status, result, and diff summary of a previously dispatched agent task.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "task_id": {"type": "string", "description": "Task ID returned by dispatch_agent_task"},
                    },
                    "required": ["task_id"],
                },
            },
            {
                "name": "save_handoff",
                "description": "Save a structured cross-account session handoff snapshot (summary, next_steps, active_files) inside internal bridge metadata so a fresh Muse account can immediately resume work when the previous account hits its quota. Does not require interactive approval.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "project_key": {
                            "type": "string",
                            "default": "default",
                            "description": "Short project identifier (alphanumeric, dots, underscores, hyphens)",
                        },
                        "summary": {"type": "string", "default": "", "description": "Current progress summary"},
                        "next_steps": {"type": "string", "default": "", "description": "Immediate next steps to resume"},
                        "active_files": {
                            "type": "array",
                            "items": {"type": "string"},
                            "default": [],
                            "description": "List of relevant file paths or symbols",
                        },
                    },
                },
            },
            {
                "name": "load_handoff",
                "description": "Load a previously saved cross-account session handoff snapshot by project_key, or pass '*' to list all available handoff keys.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "project_key": {
                            "type": "string",
                            "default": "default",
                            "description": "Project identifier to load, or '*' to list available keys",
                        },
                    },
                },
            },
        ]

    async def execute_tool(
        self,
        name: str,
        arguments: dict[str, Any],
        token_info: dict[str, Any],
    ) -> tuple[bool, Any]:
        actor = token_info.get("name") or token_info.get("id") or "mcp"
        args = arguments if isinstance(arguments, dict) else {}

        with self._lock:
            perms = dict(self._config.get("permissions") or DEFAULT_PERMISSIONS)
            default_timeout = int(self._config.get("command_timeout_s", 30))

        try:
            if name == "list_allowed_dirs":
                dirs = self._resolved_allowed_dirs()
                payload = {
                    "allowed_dirs": [
                        {"path": str(d), "exists": d.is_dir()}
                        for d in dirs
                    ]
                }
                self.audit("tool_call", status="ok", tool=name, actor=actor, detail=f"{len(dirs)} dirs")
                return False, payload

            if name == "list_files":
                if not perms.get("read_files", False):
                    raise PermissionError("read_files permission is disabled")
                raw_path = str(args.get("path") or "")
                pattern = str(args.get("glob") or "*")
                max_results = max(1, min(500, int(args.get("max_results", 100))))
                target = self.validate_path(raw_path, must_exist=True)
                if not target.is_dir():
                    raise ValueError(f"Not a directory: {raw_path}")

                def _scan() -> dict[str, Any]:
                    items: list[dict[str, Any]] = []
                    truncated = False
                    for entry in target.glob(pattern):
                        resolved_entry = entry.resolve(strict=False)
                        if not _is_within_dir(resolved_entry, target) and not any(
                            _is_within_dir(resolved_entry, r) for r in self._resolved_allowed_dirs()
                        ):
                            continue
                        if _is_sensitive_path(resolved_entry):
                            continue
                        if len(items) >= max_results:
                            truncated = True
                            break
                        try:
                            st = resolved_entry.stat()
                            items.append({
                                "path": str(resolved_entry),
                                "name": resolved_entry.name,
                                "type": "dir" if resolved_entry.is_dir() else "file",
                                "size": st.st_size if resolved_entry.is_file() else 0,
                                "mtime": int(st.st_mtime),
                            })
                        except OSError:
                            continue
                    return {
                        "path": str(target),
                        "glob": pattern,
                        "count": len(items),
                        "truncated": truncated,
                        "items": items,
                    }

                res = await asyncio.to_thread(_scan)
                self.audit("tool_call", status="ok", tool=name, actor=actor, detail=f"{target} ({res['count']} items)")
                return False, res

            if name == "read_file":
                if not perms.get("read_files", False):
                    raise PermissionError("read_files permission is disabled")
                raw_path = str(args.get("path") or "")
                start_line = max(1, int(args.get("start_line", 1)))
                max_lines = max(1, min(1000, int(args.get("max_lines", 200))))
                target = self.validate_path(raw_path, must_exist=True)
                if not target.is_file():
                    raise ValueError(f"Not a file: {raw_path}")

                def _read() -> dict[str, Any]:
                    size = target.stat().st_size
                    if size > READ_FILE_MAX_BYTES:
                        raise ValueError(
                            f"File exceeds {READ_FILE_MAX_BYTES // (1024 * 1024)} MB safety limit ({size} bytes)"
                        )
                    with open(target, "r", encoding="utf-8", errors="replace") as f:
                        all_lines = f.readlines()
                    total = len(all_lines)
                    slice_lines = all_lines[start_line - 1 : start_line - 1 + max_lines]
                    end_line = start_line + len(slice_lines) - 1 if slice_lines else start_line - 1
                    return {
                        "path": str(target),
                        "start_line": start_line,
                        "end_line": end_line,
                        "total_lines": total,
                        "truncated": end_line < total,
                        "content": "".join(slice_lines),
                    }

                res = await asyncio.to_thread(_read)
                self.audit("tool_call", status="ok", tool=name, actor=actor, detail=f"{target} L{start_line}-{res['end_line']}")
                return False, res

            if name == "write_file":
                if not perms.get("write_files", False):
                    raise PermissionError("write_files permission is disabled")
                raw_path = str(args.get("path") or "")
                content = args.get("content")
                if not isinstance(content, str):
                    raise ValueError("content must be a string")
                target = self.validate_path(raw_path, must_exist=False)
                # Ensure parent is also inside allowed_dirs and not sensitive
                self.validate_path(str(target.parent), must_exist=False)

                ok, reason = await self.request_approval(
                    tool="write_file",
                    summary=f"Write {len(content.encode('utf-8'))} bytes to {target.name}",
                    details={
                        "path": str(target),
                        "bytes": len(content.encode("utf-8")),
                        "exists": target.exists(),
                        "preview": content[:400],
                    },
                    actor=actor,
                    allow_timed_grant=True,
                )
                if not ok:
                    self.audit("tool_call", status="denied", tool=name, actor=actor, detail=f"{target}: {reason}")
                    return True, {"error": reason}

                def _write() -> dict[str, Any]:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    data = content.encode("utf-8")
                    with open(target, "wb") as f:
                        f.write(data)
                    return {"ok": True, "path": str(target), "bytes_written": len(data)}

                res = await asyncio.to_thread(_write)
                self.audit("tool_call", status="ok", tool=name, actor=actor, detail=f"Wrote {res['bytes_written']}B to {target}")
                return False, res

            if name == "run_command":
                if not perms.get("run_commands", False):
                    raise PermissionError("run_commands permission is disabled")
                raw_cwd = str(args.get("cwd") or "")
                command = str(args.get("command") or "").strip()
                if not command:
                    raise ValueError("command must be a non-empty string")
                req_timeout = int(args.get("timeout", default_timeout))
                timeout_s = max(1, min(default_timeout, req_timeout, 120))
                cwd_path = self.validate_path(raw_cwd, must_exist=True)
                if not cwd_path.is_dir():
                    raise ValueError(f"cwd is not a directory: {raw_cwd}")

                ok, reason = await self.request_approval(
                    tool="run_command",
                    summary=f"Run command in {cwd_path.name}: {command[:80]}",
                    details={
                        "cwd": str(cwd_path),
                        "command": command[:1000],
                        "timeout": timeout_s,
                    },
                    actor=actor,
                    allow_timed_grant=True,
                )
                if not ok:
                    self.audit("tool_call", status="denied", tool=name, actor=actor, detail=f"{command[:80]}: {reason}")
                    return True, {"error": reason}

                def _exec_cmd() -> dict[str, Any]:
                    kwargs: dict[str, Any] = {
                        "shell": True,
                        "cwd": str(cwd_path),
                        "stdout": subprocess.PIPE,
                        "stderr": subprocess.PIPE,
                        "timeout": timeout_s,
                    }
                    if os.name == "nt":
                        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
                    timed_out = False
                    try:
                        proc = subprocess.run(command, **kwargs)
                        rc = proc.returncode
                        out_b = proc.stdout or b""
                        err_b = proc.stderr or b""
                    except subprocess.TimeoutExpired as exc:
                        timed_out = True
                        rc = -1
                        out_b = exc.stdout or b""
                        err_b = exc.stderr or b""

                    truncated = False
                    combined_len = len(out_b) + len(err_b)
                    if combined_len > COMMAND_OUTPUT_MAX_BYTES:
                        truncated = True
                        # Allocate up to 24KB stdout, 8KB stderr (or proportional)
                        max_out = min(len(out_b), 24 * 1024)
                        max_err = max(0, COMMAND_OUTPUT_MAX_BYTES - max_out)
                        out_b = out_b[:max_out]
                        err_b = err_b[:max_err]

                    return {
                        "cwd": str(cwd_path),
                        "command": command,
                        "exit_code": rc,
                        "timed_out": timed_out,
                        "truncated": truncated,
                        "stdout": out_b.decode("utf-8", errors="replace"),
                        "stderr": err_b.decode("utf-8", errors="replace"),
                    }

                res = await asyncio.to_thread(_exec_cmd)
                self.audit(
                    "tool_call",
                    status="ok" if res["exit_code"] == 0 else "error",
                    tool=name,
                    actor=actor,
                    detail=f"rc={res['exit_code']} cmd={command[:80]}",
                )
                return False, res

            if name == "dispatch_agent_task":
                if not perms.get("agent_inbox", False):
                    raise PermissionError("agent_inbox permission is disabled")
                title = str(args.get("title") or "").strip()
                instructions = str(args.get("instructions") or "").strip()
                target_agent = str(args.get("target_agent") or "antigravity").strip()
                workspace_dir = str(args.get("workspace_dir") or "").strip()
                if not title or not instructions:
                    raise ValueError("title and instructions are required")
                if workspace_dir:
                    ws_path = self.validate_path(workspace_dir, must_exist=True)
                    if not ws_path.is_dir():
                        raise ValueError(f"workspace_dir is not a directory: {workspace_dir}")
                    workspace_dir = str(ws_path)

                ok, reason = await self.request_approval(
                    tool="dispatch_agent_task",
                    summary=f"Dispatch task to {target_agent}: {title[:80]}",
                    details={
                        "title": title[:200],
                        "target_agent": target_agent,
                        "workspace_dir": workspace_dir,
                        "instructions": instructions[:600],
                    },
                    actor=actor,
                    allow_timed_grant=False,
                )
                if not ok:
                    self.audit("tool_call", status="denied", tool=name, actor=actor, detail=f"{title[:80]}: {reason}")
                    return True, {"error": reason}

                task = self.create_task(
                    title=title,
                    instructions=instructions,
                    target_agent=target_agent,
                    workspace_dir=workspace_dir,
                    requested_by=actor,
                )
                self.audit("tool_call", status="ok", tool=name, actor=actor, detail=f"Created {task['id']}: {title[:80]}")
                return False, {"ok": True, "task_id": task["id"], "task": task}

            if name == "get_agent_task":
                task_id = str(args.get("task_id") or "").strip()
                if not task_id:
                    raise ValueError("task_id is required")
                task = self.get_task(task_id)
                if not task:
                    raise FileNotFoundError(f"Task not found: {task_id}")
                self.audit("tool_call", status="ok", tool=name, actor=actor, detail=f"{task_id} ({task['status']})")
                return False, task

            if name == "save_handoff":
                project_key = str(args.get("project_key") or "default")
                summary = str(args.get("summary") or "")
                next_steps = str(args.get("next_steps") or "")
                active_files = args.get("active_files")
                snapshot = self.save_handoff(
                    project_key=project_key,
                    summary=summary,
                    next_steps=next_steps,
                    active_files=active_files,
                    saved_by=actor,
                )
                self.audit("tool_call", status="ok", tool=name, actor=actor, detail=f"Saved handoff '{snapshot['project_key']}'")
                return False, {"ok": True, **snapshot}

            if name == "load_handoff":
                project_key = str(args.get("project_key") or "default")
                res = self.load_handoff(project_key=project_key)
                self.audit(
                    "tool_call",
                    status="ok",
                    tool=name,
                    actor=actor,
                    detail=f"Load handoff '{project_key}' (found={res.get('found')})",
                )
                return False, res

            raise ValueError(f"Unknown tool: {name}")

        except Exception as exc:
            self.audit("tool_call", status="error", tool=name, actor=actor, detail=str(exc))
            return True, {"error": str(exc)}


# ---------------------------------------------------------------------------
# Pydantic Models for Admin APIs
# ---------------------------------------------------------------------------


class BridgeConfigPatch(BaseModel):
    enabled: bool | None = None
    permissions: dict[str, bool] | None = None
    remote_approval_enabled: bool | None = None
    approval_pin: str | None = None
    command_timeout_s: int | None = Field(default=None, ge=5, le=120)
    allowed_dirs: list[str] | None = None
    add_dir: str | None = None
    remove_dir: str | None = None


class BridgeTokenCreate(BaseModel):
    name: str = "Bridge Token"


class ApprovalDecisionRequest(BaseModel):
    decision: str
    timed_grant_minutes: int = Field(default=0, ge=0, le=60)


class BridgeTaskPatch(BaseModel):
    status: str | None = None
    result: str | None = None
    diff_summary: str | None = None


class ApprovalPinLogin(BaseModel):
    pin: str


# ---------------------------------------------------------------------------
# Standalone Mobile /approval HTML Page
# ---------------------------------------------------------------------------


def _render_approval_html(authenticated: bool) -> str:
    auth_js = "true" if authenticated else "false"
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no" />
<title>Muse2Grid PC Bridge — Approval</title>
<style>
  :root {{
    --bg: #0b0d12; --card: #141822; --border: #242b3d; --text: #eef2ff;
    --muted: #8b95b0; --ok: #16a34a; --warn: #d97706; --danger: #dc2626; --accent: #3b82f6;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: var(--bg); color: var(--text); padding: 16px; min-height: 100vh;
  }}
  .wrap {{ max-width: 520px; margin: 0 auto; }}
  header {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 16px; }}
  h1 {{ font-size: 18px; margin: 0; letter-spacing: -0.01em; }}
  .badge {{ font-size: 12px; padding: 4px 10px; border-radius: 999px; background: #1e293b; color: var(--muted); }}
  .card {{
    background: var(--card); border: 1px solid var(--border); border-radius: 14px;
    padding: 16px; margin-bottom: 14px;
  }}
  label {{ display: block; font-size: 13px; color: var(--muted); margin-bottom: 8px; }}
  input[type="password"] {{
    width: 100%; padding: 14px; font-size: 18px; letter-spacing: 0.2em; text-align: center;
    background: #0d1018; color: var(--text); border: 1px solid var(--border); border-radius: 10px;
  }}
  button {{
    cursor: pointer; border: 0; border-radius: 10px; font-weight: 600; font-size: 14px;
    padding: 12px 14px; color: #fff; transition: opacity .15s;
  }}
  button:active {{ opacity: 0.8; }}
  .btn-primary {{ background: var(--accent); width: 100%; margin-top: 12px; }}
  .btn-ok {{ background: var(--ok); flex: 1; }}
  .btn-grant {{ background: var(--warn); flex: 1; }}
  .btn-no {{ background: #374151; flex: 1; }}
  .btn-kill {{ background: var(--danger); width: 100%; margin-top: 8px; padding: 14px; font-size: 15px; }}
  .btn-ghost {{ background: transparent; border: 1px solid var(--border); color: var(--muted); padding: 6px 10px; font-size: 12px; }}
  .row {{ display: flex; gap: 8px; margin-top: 12px; }}
  .meta {{ font-size: 12px; color: var(--muted); margin: 4px 0 8px; }}
  pre {{
    background: #0a0c10; border: 1px solid var(--border); border-radius: 8px;
    padding: 10px; font-size: 12px; overflow-x: auto; white-space: pre-wrap; word-break: break-word;
    margin: 8px 0 0; color: #cbd5e1;
  }}
  .err {{ color: #f87171; font-size: 13px; margin-top: 8px; }}
  .empty {{ text-align: center; color: var(--muted); padding: 28px 10px; font-size: 14px; }}
  .hidden {{ display: none; }}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <h1>PC Bridge Approval</h1>
    <button id="logoutBtn" class="btn-ghost hidden" onclick="doLogout()">Sign out</button>
  </header>

  <div id="loginBox" class="card hidden">
    <label for="pinInput">Enter Operator Approval PIN</label>
    <input id="pinInput" type="password" inputmode="numeric" autocomplete="one-time-code" placeholder="••••••" />
    <button class="btn-primary" onclick="doLogin()">Unlock</button>
    <div id="loginErr" class="err"></div>
  </div>

  <div id="appBox" class="hidden">
    <div class="card" style="display:flex;justify-content:space-between;align-items:center;">
      <div>
        <div style="font-size:13px;color:var(--muted);">Timed Grant</div>
        <div id="grantTxt" style="font-weight:600;margin-top:2px;">Inactive</div>
      </div>
      <span id="pollBadge" class="badge">Live</span>
    </div>

    <div id="pendingList"></div>

    <div class="card" style="border-color:#5c1d1d;">
      <div style="font-size:13px;color:#fca5a5;margin-bottom:4px;font-weight:600;">L1 Emergency Kill Switch</div>
      <div style="font-size:12px;color:var(--muted);">Stops Cloudflare tunnel, disables PC Bridge, and rejects all pending requests immediately.</div>
      <button class="btn-kill" onclick="doKill()">ACTIVATE KILL SWITCH</button>
    </div>
  </div>
</div>

<script>
let authed = {auth_js};
let timer = null;

function esc(s) {{
  return String(s ?? "").replace(/[&<>"']/g, c => ({{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}}[c]));
}}

function renderMode() {{
  document.getElementById("loginBox").classList.toggle("hidden", authed);
  document.getElementById("appBox").classList.toggle("hidden", !authed);
  document.getElementById("logoutBtn").classList.toggle("hidden", !authed);
  if (authed) {{
    pollPending();
    if (!timer) timer = setInterval(pollPending, 2000);
  }} else if (timer) {{
    clearInterval(timer);
    timer = null;
  }}
}}

async function doLogin() {{
  const pin = document.getElementById("pinInput").value.trim();
  const errEl = document.getElementById("loginErr");
  errEl.textContent = "";
  const r = await fetch("/approval/login", {{
    method: "POST",
    headers: {{"Content-Type": "application/json"}},
    body: JSON.stringify({{pin}})
  }});
  if (r.ok) {{
    document.getElementById("pinInput").value = "";
    authed = true;
    renderMode();
  }} else {{
    const j = await r.json().catch(() => ({{}}));
    errEl.textContent = j.detail || "Login failed";
  }}
}}

async function doLogout() {{
  await fetch("/approval/logout", {{method: "POST"}});
  authed = false;
  renderMode();
}}

async function pollPending() {{
  try {{
    const r = await fetch("/approval/api/pending");
    if (r.status === 401) {{ authed = false; renderMode(); return; }}
    if (!r.ok) return;
    const data = await r.json();
    const rem = data.timed_grant_remaining_s || 0;
    document.getElementById("grantTxt").textContent = rem > 0 ? Math.ceil(rem / 60) + "m remaining (" + rem + "s)" : "Inactive";
    const list = data.pending || [];
    const el = document.getElementById("pendingList");
    if (!list.length) {{
      el.innerHTML = '<div class="card empty">No pending approval requests.</div>';
      return;
    }}
    el.innerHTML = list.map(item => `
      <div class="card">
        <div style="display:flex;justify-content:space-between;align-items:center;">
          <strong>${{esc(item.tool)}}</strong>
          <span class="badge">${{esc(item.remaining_s)}}s left</span>
        </div>
        <div class="meta">From: ${{esc(item.actor)}} • ID: ${{esc(item.id)}}</div>
        <div style="font-size:14px;">${{esc(item.summary)}}</div>
        <pre>${{esc(JSON.stringify(item.details, null, 2))}}</pre>
        <div class="row">
          <button class="btn-ok" onclick="decide('${{esc(item.id)}}','approve',0)">Approve</button>
          <button class="btn-grant" onclick="decide('${{esc(item.id)}}','approve',10)">+10m</button>
          <button class="btn-no" onclick="decide('${{esc(item.id)}}','reject',0)">Reject</button>
        </div>
      </div>
    `).join("");
  }} catch (e) {{}}
}}

async function decide(id, decision, minutes) {{
  await fetch("/approval/api/decide/" + encodeURIComponent(id), {{
    method: "POST",
    headers: {{"Content-Type": "application/json"}},
    body: JSON.stringify({{decision, timed_grant_minutes: minutes}})
  }});
  pollPending();
}}

async function doKill() {{
  if (!confirm("Activate L1 Emergency Kill Switch? This stops the tunnel and disables PC Bridge.")) return;
  const r = await fetch("/approval/api/kill", {{method: "POST"}});
  if (r.ok) {{
    alert("Kill switch activated. PC Bridge is now OFF.");
    authed = false;
    renderMode();
  }}
}}

document.getElementById("pinInput").addEventListener("keydown", e => {{
  if (e.key === "Enter") doLogin();
}});

renderMode();
</script>
</body>
</html>"""


# ---------------------------------------------------------------------------
# Singleton & Router Factory
# ---------------------------------------------------------------------------

_BRIDGE_MANAGER: PCBridgeManager | None = None


def get_bridge_manager(cfg: Any | None = None) -> PCBridgeManager:
    global _BRIDGE_MANAGER
    if _BRIDGE_MANAGER is None:
        if cfg is None:
            from config import CFG
            cfg = CFG
        _BRIDGE_MANAGER = PCBridgeManager(cfg)
    return _BRIDGE_MANAGER


def bridge_shutdown() -> None:
    if _BRIDGE_MANAGER is not None:
        _BRIDGE_MANAGER.shutdown()


def create_bridge_router(cfg: Any, admin_auth: Any) -> APIRouter:
    mgr = get_bridge_manager(cfg)
    router = APIRouter()

    # ------------------------------------------------------------------
    # 1. Streamable HTTP MCP Endpoint (/mcp/bridge) — Bridge Token ONLY
    # ------------------------------------------------------------------

    @router.get("/mcp/bridge")
    async def mcp_bridge_health(authorization: str | None = Header(default=None)):
        mgr.authenticate_bridge_token(authorization)
        return {
            "ok": True,
            "service": "muse2grid-pc-bridge",
            "protocol": "mcp-streamable-http",
            "protocolVersion": MCP_PROTOCOL_VERSION,
            "enabled": True,
            "tools": [t["name"] for t in mgr.mcp_tools_schema()],
        }

    async def _handle_jsonrpc_message(
        msg: Any,
        token_info: dict[str, Any],
    ) -> dict[str, Any] | None:
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or "method" not in msg:
            return {
                "jsonrpc": "2.0",
                "id": msg.get("id") if isinstance(msg, dict) else None,
                "error": {"code": -32600, "message": "Invalid JSON-RPC 2.0 request"},
            }

        req_id = msg.get("id")
        method = str(msg.get("method") or "")
        params = msg.get("params") if isinstance(msg.get("params"), dict) else {}

        # Notifications have no id -> no JSON-RPC response body
        if method.startswith("notifications/") or req_id is None and method == "notifications/initialized":
            return None

        if method == "initialize":
            client_ver = str(params.get("protocolVersion") or MCP_PROTOCOL_VERSION)
            chosen_ver = client_ver if client_ver in SUPPORTED_MCP_VERSIONS else MCP_PROTOCOL_VERSION
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": chosen_ver,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": "muse2grid-pc-bridge", "version": "1.0.0"},
                },
            }

        if method == "ping":
            return {"jsonrpc": "2.0", "id": req_id, "result": {}}

        if method == "tools/list":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"tools": mgr.mcp_tools_schema()},
            }

        if method == "tools/call":
            tool_name = str(params.get("name") or "")
            tool_args = params.get("arguments") or {}
            if not tool_name:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32602, "message": "Missing tool name"},
                }
            is_err, payload = await mgr.execute_tool(tool_name, tool_args, token_info)
            text = json.dumps(payload, ensure_ascii=False, indent=2)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": text}],
                    "isError": is_err,
                },
            }

        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }

    @router.post("/mcp/bridge")
    async def mcp_bridge_rpc(
        request: Request,
        authorization: str | None = Header(default=None),
    ):
        token_info = mgr.authenticate_bridge_token(authorization)
        try:
            body = await request.json()
        except Exception:
            return JSONResponse(
                status_code=400,
                content={
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": "Parse error: invalid JSON"},
                },
            )

        if isinstance(body, list):
            if not body:
                return JSONResponse(
                    status_code=400,
                    content={
                        "jsonrpc": "2.0",
                        "id": None,
                        "error": {"code": -32600, "message": "Empty batch"},
                    },
                )
            responses = []
            for item in body:
                r = await _handle_jsonrpc_message(item, token_info)
                if r is not None:
                    responses.append(r)
            if not responses:
                return Response(status_code=202)
            return JSONResponse(content=responses)

        resp = await _handle_jsonrpc_message(body, token_info)
        if resp is None:
            return Response(status_code=202)
        return JSONResponse(content=resp)

    # ------------------------------------------------------------------
    # 2. Admin APIs (/admin/bridge/*) — Protected by app.py admin_auth
    # ------------------------------------------------------------------

    @router.get("/admin/bridge/status")
    def admin_bridge_status(_=Depends(admin_auth)):
        return mgr.get_status()

    @router.patch("/admin/bridge/config")
    def admin_bridge_config(req: BridgeConfigPatch, _=Depends(admin_auth)):
        return mgr.update_config(req.model_dump(exclude_unset=True))

    @router.post("/admin/bridge/tokens")
    def admin_bridge_create_token(req: BridgeTokenCreate, _=Depends(admin_auth)):
        raw_token, meta = mgr.create_token(req.name)
        return {"ok": True, "token": raw_token, "token_meta": meta}

    @router.delete("/admin/bridge/tokens/{token_id}")
    def admin_bridge_revoke_token(token_id: str, _=Depends(admin_auth)):
        if not mgr.revoke_token(token_id):
            raise HTTPException(404, f"Token not found: {token_id}")
        return {"ok": True, "id": token_id, "revoked": True}

    @router.get("/admin/bridge/approvals")
    def admin_bridge_approvals(_=Depends(admin_auth)):
        return {
            "pending": mgr.list_pending_approvals(),
            "timed_grant_remaining_s": mgr.timed_grant_remaining(),
            "timed_grant_until": int(mgr._timed_grant_until) if mgr.has_active_timed_grant() else 0,
        }

    @router.post("/admin/bridge/approvals/{req_id}/decide")
    def admin_bridge_decide_approval(
        req_id: str,
        req: ApprovalDecisionRequest,
        _=Depends(admin_auth),
    ):
        return mgr.decide_approval(
            req_id=req_id,
            decision=req.decision,
            timed_grant_minutes=req.timed_grant_minutes,
            actor="admin",
        )

    @router.post("/admin/bridge/tunnel/install")
    async def admin_bridge_tunnel_install(_=Depends(admin_auth)):
        return await asyncio.to_thread(mgr.install_cloudflared_sync)

    @router.post("/admin/bridge/tunnel/start")
    async def admin_bridge_tunnel_start(_=Depends(admin_auth)):
        return await asyncio.to_thread(mgr.start_tunnel_sync)

    @router.post("/admin/bridge/tunnel/stop")
    async def admin_bridge_tunnel_stop(_=Depends(admin_auth)):
        return await asyncio.to_thread(mgr.stop_tunnel_sync)

    @router.post("/admin/bridge/kill")
    def admin_bridge_kill(_=Depends(admin_auth)):
        return mgr.emergency_kill(actor="admin")

    @router.get("/admin/bridge/tasks")
    def admin_bridge_tasks(_=Depends(admin_auth)):
        return {"tasks": mgr.list_tasks()}

    @router.patch("/admin/bridge/tasks/{task_id}")
    def admin_bridge_update_task(
        task_id: str,
        req: BridgeTaskPatch,
        _=Depends(admin_auth),
    ):
        task = mgr.update_task(task_id, req.model_dump(exclude_unset=True))
        return {"ok": True, "task": task}

    @router.get("/admin/bridge/audit")
    def admin_bridge_audit(limit: int = 100, _=Depends(admin_auth)):
        return {"entries": mgr.get_audit_entries(limit=limit)}

    @router.get("/admin/bridge/handoffs")
    def admin_bridge_handoffs(_=Depends(admin_auth)):
        return {"handoffs": mgr.list_handoffs()}

    @router.delete("/admin/bridge/handoffs/{project_key}")
    def admin_bridge_delete_handoff(project_key: str, _=Depends(admin_auth)):
        if not mgr.delete_handoff(project_key):
            raise HTTPException(404, f"Handoff not found: {project_key}")
        return {"ok": True, "project_key": _sanitize_handoff_key(project_key), "deleted": True}

    # ------------------------------------------------------------------
    # 3. Standalone Mobile /approval Page (404 when disabled or no PIN)
    # ------------------------------------------------------------------

    def _guard_remote_approval() -> None:
        if not mgr.is_remote_approval_ready():
            raise HTTPException(404, "Not Found")

    def _require_approval_cookie(request: Request) -> None:
        _guard_remote_approval()
        sid = request.cookies.get(APPROVAL_COOKIE_NAME)
        if not mgr.verify_approval_session(sid):
            raise HTTPException(401, "Approval session required")

    @router.get("/approval", response_class=HTMLResponse)
    def approval_page(request: Request):
        _guard_remote_approval()
        sid = request.cookies.get(APPROVAL_COOKIE_NAME)
        authed = mgr.verify_approval_session(sid)
        return HTMLResponse(content=_render_approval_html(authed))

    @router.post("/approval/login")
    def approval_login(req: ApprovalPinLogin, request: Request, response: Response):
        _guard_remote_approval()
        client_ip = (request.client.host if request.client else "") or "unknown"
        sid = mgr.login_approval_pin(req.pin, client_ip)
        is_https = (
            request.url.scheme == "https"
            or request.headers.get("x-forwarded-proto", "").lower() == "https"
        )
        response.set_cookie(
            key=APPROVAL_COOKIE_NAME,
            value=sid,
            max_age=APPROVAL_SESSION_TTL_S,
            httponly=True,
            samesite="lax",
            secure=is_https,
            path="/approval",
        )
        return {"ok": True}

    @router.post("/approval/logout")
    def approval_logout(request: Request, response: Response):
        _guard_remote_approval()
        mgr.logout_approval_session(request.cookies.get(APPROVAL_COOKIE_NAME))
        response.delete_cookie(key=APPROVAL_COOKIE_NAME, path="/approval")
        return {"ok": True}

    @router.get("/approval/api/pending")
    def approval_api_pending(request: Request):
        _require_approval_cookie(request)
        return {
            "pending": mgr.list_pending_approvals(),
            "timed_grant_remaining_s": mgr.timed_grant_remaining(),
        }

    @router.post("/approval/api/decide/{req_id}")
    def approval_api_decide(req_id: str, req: ApprovalDecisionRequest, request: Request):
        _require_approval_cookie(request)
        return mgr.decide_approval(
            req_id=req_id,
            decision=req.decision,
            timed_grant_minutes=req.timed_grant_minutes,
            actor="mobile_approval",
        )

    @router.post("/approval/api/kill")
    def approval_api_kill(request: Request):
        _require_approval_cookie(request)
        return mgr.emergency_kill(actor="mobile_approval")

    return router
