"""Internal helper."""
from __future__ import annotations

import datetime
import json
import os
import re
import tempfile
import threading
import time
import uuid

from proxy import public_proxy

_LOCK = threading.Lock()

# engine
# hatch_vml optional
ESSENTIAL_COOKIES = ("hatch_sess",)


def _is_pos(v) -> bool:
    try:
        return int(v) > 0
    except (TypeError, ValueError):
        return False


# hatch_vml 2 —— cookie
# synced_at cookie 4 cookie
# expires hatch_vml expires + 2
# hatch_native_auth_device 30
VML_TTL = 2 * 86400


def min_expiry(cookies_exp: dict | None) -> int | None:
    """Internal helper."""
    if not cookies_exp:
        return None
    vals = []
    for name in ESSENTIAL_COOKIES:
        v = cookies_exp.get(name)
        try:
            v = int(v)
        except (TypeError, ValueError):
            continue
        if v > 0:
            vals.append(v)
    if not vals:
        for v in cookies_exp.values():
            try:
                v = int(v)
            except (TypeError, ValueError):
                continue
            if v > 0:
                vals.append(v)
    return min(vals) if vals else None


def account_expiry(cookies_exp: dict | None,
                   base_ts: int | None = None) -> int | None:
    """Internal helper."""
    ce = cookies_exp or {}
    vml = ce.get("hatch_vml")
    if _is_pos(vml):
        return int(vml)
    if base_ts:
        return int(base_ts) + VML_TTL
    return min_expiry(ce)


def _read(path: str, default):
    if not os.path.isfile(path):
        return default
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return default


def _write(path: str, obj):
    d = os.path.dirname(path)
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


_MONTHS_MAP = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}


def parse_weekly_reset_ts(weekly_reset: str | None, now: int | None = None) -> int | None:
    """Internal helper."""
    if not weekly_reset:
        return None
    s = str(weekly_reset).strip()
    if not s:
        return None
    now_ts = int(now if now is not None else time.time())
    now_dt = datetime.datetime.fromtimestamp(now_ts)

    hour, minute = 9, 0
    tm = re.search(r"(\d{1,2}):(\d{2})(?:\s*(am|pm))?", s, re.I)
    if tm:
        h, m = int(tm.group(1)), int(tm.group(2))
        ampm = (tm.group(3) or "").lower()
        if ampm == "pm" and h < 12:
            h += 12
        elif ampm == "am" and h == 12:
            h = 0
        if 0 <= h <= 23 and 0 <= m <= 59:
            hour, minute = h, m

    year, month, day = None, None, None

    # ISO: 2026-12-15
    m_iso = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", s)
    if m_iso:
        year, month, day = int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3))

    # Chinese: 20261215 or 1215
    if month is None:
        m_zh = None
        if m_zh:
            year = int(m_zh.group(1)) if m_zh.group(1) else None
            month, day = int(m_zh.group(2)), int(m_zh.group(3))

    # English: Dec 15 / Dec 15, 2026 / 15 Dec 2026
    if month is None:
        m_en = re.search(r"\b([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(\d{4}))?\b", s)
        if m_en and m_en.group(1).lower() in _MONTHS_MAP:
            month = _MONTHS_MAP[m_en.group(1).lower()]
            day = int(m_en.group(2))
            year = int(m_en.group(3)) if m_en.group(3) else None

    if month is None:
        m_en2 = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]{3,9})\.?(?:,?\s+(\d{4}))?\b", s)
        if m_en2 and m_en2.group(2).lower() in _MONTHS_MAP:
            day = int(m_en2.group(1))
            month = _MONTHS_MAP[m_en2.group(2).lower()]
            year = int(m_en2.group(3)) if m_en2.group(3) else None

    if month is None or day is None:
        return None

    cand_year = year or now_dt.year
    try:
        dt = datetime.datetime(cand_year, month, day, hour, minute)
    except ValueError:
        return None
    if year is None and int(dt.timestamp()) <= now_ts - 3600:
        try:
            dt = datetime.datetime(cand_year + 1, month, day, hour, minute)
        except ValueError:
            return None
    return int(dt.timestamp())


class Store:
    def __init__(self, cfg):
        self.cfg = cfg
        self.accounts: list[dict] = _read(cfg.accounts_file, [])
        for a in self.accounts:
            ce = a.get("cookies_exp") or {}
            if _is_pos(ce.get("hatch_vml")):
                a["expires_at"] = int(ce["hatch_vml"])
            if "tier" not in a:
                a["tier"] = "pool"
        self.tasks: dict[str, dict] = _read(cfg.tasks_file, {})
        default_limit = getattr(cfg, "weekly_limit_pct", 80)
        saved_policy = _read(getattr(cfg, "pool_policy_file", ""), {})
        self.pool_policy: dict = {
            "weekly_guard_enabled": bool(saved_policy.get("weekly_guard_enabled", True)),
            "weekly_limit_pct": max(5, min(100, int(saved_policy.get("weekly_limit_pct", default_limit)))),
            "auto_check_every": max(1, min(200, int(saved_policy.get("auto_check_every", 10)))),
        }

    # ---------- Havuz Politikası & Soğuma (Cooldown) ----------
    def get_pool_policy(self) -> dict:
        return dict(self.pool_policy)

    def set_pool_policy(self, weekly_limit_pct: int | None = None,
                        auto_check_every: int | None = None,
                        weekly_guard_enabled: bool | None = None) -> dict:
        with _LOCK:
            if weekly_guard_enabled is not None:
                self.pool_policy["weekly_guard_enabled"] = bool(weekly_guard_enabled)
            if weekly_limit_pct is not None:
                self.pool_policy["weekly_limit_pct"] = max(5, min(100, int(weekly_limit_pct)))
            if auto_check_every is not None:
                self.pool_policy["auto_check_every"] = max(1, min(200, int(auto_check_every)))
            policy_path = getattr(self.cfg, "pool_policy_file", None)
            if policy_path:
                _write(policy_path, self.pool_policy)
            self._recompute_cooldowns_locked()
            _write(self.cfg.accounts_file, self.accounts)
            return dict(self.pool_policy)

    @staticmethod
    def is_account_vip(acc: dict) -> bool:
        return acc.get("tier") == "vip30"

    def is_account_in_cooldown(self, acc: dict, now: int | None = None) -> bool:
        if self.is_account_vip(acc):
            return False
        if acc.get("cooldown_override") == "active":
            return False
        now_ts = int(now if now is not None else time.time())
        guard_on = bool(self.pool_policy.get("weekly_guard_enabled", True))
        if guard_on:
            limit_pct = self.pool_policy.get("weekly_limit_pct", 80)
            q = acc.get("quota") or {}
            pct = q.get("weekly_used_pct") if q.get("found") else None
            if pct is not None and pct >= limit_pct:
                return True
        cu = acc.get("cooldown_until")
        if cu and int(cu) > now_ts and (guard_on or acc.get("cooldown_manual")):
            return True
        return False

    def _recompute_cooldowns_locked(self):
        now_ts = int(time.time())
        guard_on = bool(self.pool_policy.get("weekly_guard_enabled", True))
        limit_pct = self.pool_policy.get("weekly_limit_pct", 80)
        for a in self.accounts:
            if self.is_account_vip(a):
                continue
            if not guard_on:
                if not a.get("cooldown_manual"):
                    a["cooldown_until"] = None
                    a["cooldown_reason"] = ""
                    a["cooldown_override"] = None
                continue
            q = a.get("quota") or {}
            if not q.get("found") or q.get("weekly_used_pct") is None:
                continue
            pct = q["weekly_used_pct"]
            if pct >= limit_pct:
                if a.get("cooldown_override") != "active":
                    if not a.get("cooldown_until") or int(a["cooldown_until"]) <= now_ts:
                        a["cooldown_until"] = (
                            parse_weekly_reset_ts(q.get("weekly_reset"), now_ts)
                            or (now_ts + 7 * 86400)
                        )
                    a["cooldown_reason"] = f"Weekly usage {pct}% ≥ {limit_pct}%"
            else:
                if not a.get("cooldown_manual"):
                    a["cooldown_until"] = None
                    a["cooldown_reason"] = ""
                    a["cooldown_override"] = None

    def apply_quota(self, aid: str, quota: dict) -> dict | None:
        """Kota okumasını kaydeder; eşiğe ulaşan hesabı otomatik soğumaya alır, sıfırlananı geri döndürür."""
        with _LOCK:
            now_ts = int(time.time())
            guard_on = bool(self.pool_policy.get("weekly_guard_enabled", True))
            limit_pct = self.pool_policy.get("weekly_limit_pct", 80)
            for a in self.accounts:
                if a["id"] == aid:
                    a["quota"] = quota
                    if guard_on and not self.is_account_vip(a) and quota.get("found") and quota.get("weekly_used_pct") is not None:
                        pct = quota["weekly_used_pct"]
                        if pct >= limit_pct:
                            reset_ts = parse_weekly_reset_ts(quota.get("weekly_reset"), now_ts)
                            a["cooldown_until"] = reset_ts or (now_ts + 7 * 86400)
                            a["cooldown_reason"] = f"Weekly usage {pct}% ≥ {limit_pct}%"
                            a["cooldown_override"] = None
                            a["cooldown_manual"] = False
                        else:
                            a["cooldown_until"] = None
                            a["cooldown_reason"] = ""
                            a["cooldown_override"] = None
                            a["cooldown_manual"] = False
                    _write(self.cfg.accounts_file, self.accounts)
                    return a
        return None

    def set_cooldown_manual(self, aid: str, action: str, hours: int = 168) -> dict | None:
        """action='release' zorla aktife çıkarır; action='enter' manuel soğumaya alır."""
        with _LOCK:
            now_ts = int(time.time())
            for a in self.accounts:
                if a["id"] == aid:
                    if action == "release":
                        a["cooldown_until"] = None
                        a["cooldown_reason"] = ""
                        a["cooldown_manual"] = False
                        a["cooldown_override"] = "active"
                    elif action == "enter":
                        q = a.get("quota") or {}
                        reset_ts = parse_weekly_reset_ts(q.get("weekly_reset"), now_ts)
                        a["cooldown_until"] = reset_ts or (now_ts + max(1, int(hours)) * 3600)
                        a["cooldown_reason"] = "Manually moved to cooldown"
                        a["cooldown_manual"] = True
                        a["cooldown_override"] = None
                    _write(self.cfg.accounts_file, self.accounts)
                    return a
        return None

    # ---------- ----------
    def add_account(self, cookies: dict, label: str = "",
                    cookies_exp: dict | None = None) -> dict:
        with _LOCK:
            aid = uuid.uuid4().hex[:12]
            exp = {k: int(v) for k, v in (cookies_exp or {}).items()
                   if _is_pos(v)}
            now = int(time.time())
            acc = {"id": aid, "label": label or aid, "cookies": cookies,
                   "cookies_exp": exp, "expires_at": account_expiry(exp, now),
                   "expiry_anchor": None,
                   "enabled": True, "created_at": now,
                   "last_used": None, "last_keepalive": None, "use_count": 0,
                   "ok": None, "note": "", "synced_at": None}
            self.accounts.append(acc)
            _write(self.cfg.accounts_file, self.accounts)
            return acc

    @staticmethod
    def public_account(account: dict) -> dict:
        item = {k: v for k, v in account.items() if k not in ("cookies", "proxy")}
        item["proxy"] = public_proxy(account.get("proxy"))
        item["cookie_count"] = len(account.get("cookies", {}))
        return item

    def list_accounts(self) -> list[dict]:
        out = []
        now = int(time.time())
        for a in self.accounts:
            item = self.public_account(a)
            ce = a.get("cookies_exp") or {}
            if _is_pos(ce.get("hatch_vml")):
                item["expires_at"] = int(ce["hatch_vml"])
            item["cookie_count"] = len(a.get("cookies", {}))
            item["essential_ok"] = all(
                a.get("cookies", {}).get(n) for n in ESSENTIAL_COOKIES)
            # hatch_vml expires2
            item["expires_estimated"] = not _is_pos(ce.get("hatch_vml"))
            item["tier"] = a.get("tier") or "pool"
            in_cd = self.is_account_in_cooldown(a, now)
            item["in_cooldown"] = in_cd
            cu = a.get("cooldown_until")
            if in_cd and not cu:
                q = a.get("quota") or {}
                cu = parse_weekly_reset_ts(q.get("weekly_reset"), now) or (now + 7 * 86400)
            item["cooldown_until"] = int(cu) if cu else None
            item["cooldown_remaining_sec"] = max(0, int(cu) - now) if (in_cd and cu) else None
            item["cooldown_reason"] = a.get("cooldown_reason") or ""
            item["details"] = a.get("details") or {}
            out.append(item)
        return out

    def delete_account(self, aid: str) -> bool:
        with _LOCK:
            n = len(self.accounts)
            self.accounts = [a for a in self.accounts if a["id"] != aid]
            _write(self.cfg.accounts_file, self.accounts)
            return len(self.accounts) != n

    def pick_account(self, preferred_id: str | None = None, rotate: bool = True,
                     force_rotate: bool = False, exclude_id: str | None = None,
                     exclude_ids: set[str] | list[str] | None = None,
                     record_use: bool = True,
                     prefer_lowest_quota: bool = False) -> dict | None:
        """Internal helper."""
        with _LOCK:
            now_ts = int(time.time())
            live = [
                a for a in self.accounts
                if a.get("enabled", True)
                and a.get("cookies")
                and not self.is_account_vip(a)
                and not self.is_account_in_cooldown(a, now_ts)
            ]
            if not live:
                return None
            blocked = set(exclude_ids or [])
            if exclude_id:
                blocked.add(exclude_id)
            if blocked:
                available = [a for a in live if a["id"] not in blocked]
                if available:
                    live = available
                elif exclude_ids is not None:
                    
                    return None
                elif len(live) > 1:
                    live = [a for a in live if a["id"] != exclude_id] or live
            if preferred_id and not rotate and not force_rotate:
                for a in live:
                    if a["id"] == preferred_id and a.get("ok") is not False:
                        self._sticky_id = preferred_id
                        self._sticky_count = 1
                        if record_use:
                            a["last_used"] = time.time()
                            a["use_count"] = a.get("use_count", 0) + 1
                            _write(self.cfg.accounts_file, self.accounts)
                        return a
            healthy = [a for a in live if a.get("ok") is not False]
            candidates = healthy if healthy else live
            if prefer_lowest_quota:
                def _quota_pct(acc: dict) -> int:
                    q = acc.get("quota")
                    if isinstance(q, dict) and q.get("weekly_used_pct") is not None:
                        try:
                            return int(q["weekly_used_pct"])
                        except (TypeError, ValueError):
                            return 0
                    return 0
                candidates.sort(key=lambda a: (_quota_pct(a), a.get("last_used") or 0.0, a.get("use_count") or 0))
            else:
                candidates.sort(key=lambda a: (a.get("last_used") or 0.0, a.get("use_count") or 0))
            acc = candidates[0]
            self._sticky_id = acc["id"]
            self._sticky_count = 1
            if record_use:
                acc["last_used"] = time.time()
                acc["use_count"] = acc.get("use_count", 0) + 1
                _write(self.cfg.accounts_file, self.accounts)
            return acc

    def touch_keepalive(self, aid: str, ok: bool | None = True, note: str = ""):
        """Internal helper."""
        with _LOCK:
            now_ts = int(time.time())
            for a in self.accounts:
                if a["id"] == aid:
                    if ok is not None:
                        a["ok"] = ok
                    if ok is True:
                        a["last_keepalive"] = now_ts
                        # ponytail: Cookie 48h
                        a["expires_at"] = account_expiry(
                            a.get("cookies_exp"), a.get("expiry_anchor") or a.get("created_at"))
                    if note:
                        a["note"] = note[:300]
                    a["checked_at"] = now_ts
            _write(self.cfg.accounts_file, self.accounts)

    def mark(self, aid: str, ok: bool, note: str = ""):
        with _LOCK:
            for a in self.accounts:
                if a["id"] == aid:
                    a["ok"] = ok
                    a["note"] = note[:300]
                    a["checked_at"] = int(time.time())
            _write(self.cfg.accounts_file, self.accounts)

    def get_account(self, aid: str) -> dict | None:
        for a in self.accounts:
            if a["id"] == aid:
                return a
        return None

    def update_account(self, aid: str, **kw) -> dict | None:
        """Internal helper."""
        with _LOCK:
            for a in self.accounts:
                if a["id"] == aid:
                    for k, v in kw.items():
                        if v is not None or k == "ok":
                            a[k] = v
                    if "cookies_exp" in kw and kw["cookies_exp"] is not None:
                        ce = a["cookies_exp"]
                        if _is_pos(ce.get("hatch_vml")):
                            a["expiry_anchor"] = None
                        elif not a.get("expiry_anchor"):
                            a["expiry_anchor"] = int(time.time())
                        a["expires_at"] = account_expiry(
                            ce, a.get("expiry_anchor") or a.get("created_at"))
                    _write(self.cfg.accounts_file, self.accounts)
                    return a
        return None

    def stats(self) -> dict:
        now = int(time.time())
        total = len(self.accounts)
        vip30 = sum(1 for a in self.accounts if self.is_account_vip(a))
        cooldown = sum(1 for a in self.accounts if self.is_account_in_cooldown(a, now))
        active_pool = sum(
            1 for a in self.accounts
            if not self.is_account_vip(a) and not self.is_account_in_cooldown(a, now)
        )
        no_cookie = sum(1 for a in self.accounts if not a.get("cookies"))
        enabled = sum(1 for a in self.accounts if a.get("enabled", True))
        bad = sum(1 for a in self.accounts
                  if a.get("enabled", True) and a.get("ok") is False)
        healthy = sum(1 for a in self.accounts
                      if a.get("enabled", True) and a.get("ok") is True)
        expiring = sum(1 for a in self.accounts
                       if a.get("enabled", True)
                       and a.get("expires_at")
                       and a["expires_at"] - now < 3 * 86400)
        expired = sum(1 for a in self.accounts
                      if a.get("enabled", True)
                      and a.get("expires_at") and a["expires_at"] <= now)
        return {"total": total, "enabled": enabled, "disabled": total - enabled,
                "healthy": healthy, "error": bad,
                "expiring": expiring, "expired": expired,
                "active_pool": active_pool, "cooldown": cooldown,
                "vip30": vip30, "no_cookie": no_cookie,
                "weekly_limit_pct": self.pool_policy.get("weekly_limit_pct", 80)}

    # ---------- ----------
    def create_task(self, kind: str, prompt: str) -> dict:
        with _LOCK:
            tid = "task_" + uuid.uuid4().hex[:20]
            t = {"id": tid, "object": "task", "kind": kind, "prompt": prompt,
                 "status": "queued", "created_at": int(time.time()),
                 "updated_at": int(time.time()), "result": None, "error": None}
            self.tasks[tid] = t
            _write(self.cfg.tasks_file, self.tasks)
            return t

    def update_task(self, tid: str, **kw):
        with _LOCK:
            t = self.tasks.get(tid)
            if not t:
                return None
            t.update(kw)
            t["updated_at"] = int(time.time())
            _write(self.cfg.tasks_file, self.tasks)
            return t

    def get_task(self, tid: str) -> dict | None:
        return self.tasks.get(tid)

    def list_tasks(self, limit: int = 50) -> list[dict]:
        items = sorted(self.tasks.values(),
                       key=lambda t: t.get("created_at") or 0, reverse=True)
        return items[:limit]

    def delete_task(self, tid: str) -> bool:
        with _LOCK:
            if tid in self.tasks:
                del self.tasks[tid]
                _write(self.cfg.tasks_file, self.tasks)
                return True
            return False

    def clear_tasks(self, keep: int = 0) -> int:
        with _LOCK:
            items = sorted(self.tasks.values(),
                           key=lambda t: t.get("created_at") or 0, reverse=True)
            keep_ids = {t["id"] for t in items[:keep]}
            removed = len(self.tasks) - len(keep_ids)
            self.tasks = {k: v for k, v in self.tasks.items() if k in keep_ids}
            _write(self.cfg.tasks_file, self.tasks)
            return max(0, removed)
