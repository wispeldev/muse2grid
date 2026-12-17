"""Automated test suite for PC Bridge (Two-Way Remote Muse Connector).

Covers:
1. Path traversal (`../`) & sensitive file hard-blocking (`.env`, `accounts.json`, `pc_bridge.json`, keys, cookies)
2. Strict auth isolation (Bridge token cannot access `/admin/*`, admin key cannot access `/mcp/bridge`,
   invalid/missing/revoked token -> 401, disabled bridge -> 403)
3. MCP JSON-RPC 2.0 flow (`initialize`, `tools/list`, `list_allowed_dirs`, `list_files`, `read_file`)
4. Live approval flow (`write_file` blocks pending approval -> approve succeeds, reject fails, timed grant auto-approves)
5. L1 Emergency Kill Switch (`POST /admin/bridge/kill` disables bridge & rejects pending approvals)
6. Mobile `/approval` page (404 when disabled or no PIN; 200 HTML when enabled + PIN set; PIN login & cookie session)
7. Agent Task Inbox (`dispatch_agent_task`, `get_agent_task`, `PATCH /admin/bridge/tasks/{id}`) & Audit Log

Run:
    pytest tests/test_pc_bridge.py
    python tests/test_pc_bridge.py
"""
from __future__ import annotations

import asyncio
import importlib
import json
import os
import sys
import tempfile
from http.cookies import SimpleCookie
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

ADMIN_KEY = "test-admin-secret-key"


class ASGIResponse:
    def __init__(self, status_code: int, headers: list[tuple[bytes, bytes]], body: bytes):
        self.status_code = status_code
        self.raw_headers = headers
        self.body = body
        self.headers: dict[str, str] = {}
        self.set_cookies: list[str] = []
        for k, v in headers:
            ks = k.decode("latin-1").lower()
            vs = v.decode("latin-1")
            self.headers[ks] = vs
            if ks == "set-cookie":
                self.set_cookies.append(vs)

    @property
    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")

    def json(self) -> Any:
        return json.loads(self.body)


class ASGIClient:
    """Zero-dependency async ASGI test client supporting JSON bodies and cookies."""

    def __init__(self, app: Any):
        self.app = app
        self.cookies: dict[str, str] = {}

    async def request(
        self,
        method: str,
        path: str,
        *,
        json_body: Any | None = None,
        headers: dict[str, str] | None = None,
        use_cookies: bool = True,
    ) -> ASGIResponse:
        raw_body = b""
        req_headers = {k.lower(): v for k, v in (headers or {}).items()}
        if json_body is not None:
            raw_body = json.dumps(json_body).encode("utf-8")
            req_headers.setdefault("content-type", "application/json")
        req_headers["content-length"] = str(len(raw_body))

        if use_cookies and self.cookies and "cookie" not in req_headers:
            req_headers["cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())

        if "?" in path:
            route_path, qs = path.split("?", 1)
        else:
            route_path, qs = path, ""

        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": method.upper(),
            "scheme": "http",
            "path": route_path,
            "raw_path": route_path.encode("utf-8"),
            "query_string": qs.encode("utf-8"),
            "root_path": "",
            "headers": [(k.encode("latin-1"), v.encode("latin-1")) for k, v in req_headers.items()],
            "server": ("127.0.0.1", 18610),
            "client": ("127.0.0.1", 55555),
        }

        messages: list[dict[str, Any]] = []
        sent = False

        async def receive() -> dict[str, Any]:
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": raw_body, "more_body": False}
            await asyncio.Event().wait()
            return {"type": "http.disconnect"}

        async def send(message: dict[str, Any]) -> None:
            messages.append(message)

        await self.app(scope, receive, send)

        start = next(m for m in messages if m["type"] == "http.response.start")
        body = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
        resp = ASGIResponse(start["status"], start.get("headers", []), body)

        if use_cookies:
            for sc in resp.set_cookies:
                c = SimpleCookie()
                c.load(sc)
                for name, morsel in c.items():
                    if morsel["max-age"] == "0" or morsel.value == "":
                        self.cookies.pop(name, None)
                    else:
                        self.cookies[name] = morsel.value

        return resp

    async def get(self, path: str, **kwargs: Any) -> ASGIResponse:
        return await self.request("GET", path, **kwargs)

    async def post(self, path: str, **kwargs: Any) -> ASGIResponse:
        return await self.request("POST", path, **kwargs)

    async def patch(self, path: str, **kwargs: Any) -> ASGIResponse:
        return await self.request("PATCH", path, **kwargs)

    async def delete(self, path: str, **kwargs: Any) -> ASGIResponse:
        return await self.request("DELETE", path, **kwargs)


class BridgeTestEnv:
    """Isolated Muse2Grid FastAPI app + temporary data_dir + allowed sandbox dir."""

    def __init__(self, tmp_path: Path):
        self.tmp_path = tmp_path
        self.home_dir = tmp_path / "m2g_home"
        self.home_dir.mkdir(parents=True, exist_ok=True)
        self.allowed_dir = tmp_path / "sandbox"
        self.allowed_dir.mkdir(parents=True, exist_ok=True)
        self.outside_dir = tmp_path / "outside"
        self.outside_dir.mkdir(parents=True, exist_ok=True)

        # Save env and isolate
        self._old_env = {
            k: os.environ.get(k)
            for k in ("MUSE2API_HOME", "MUSE2API_PROFILE_ROOT", "MUSE2API_KEY")
        }
        os.environ["MUSE2API_HOME"] = str(self.home_dir)
        os.environ["MUSE2API_PROFILE_ROOT"] = str(self.home_dir)
        os.environ["MUSE2API_KEY"] = ADMIN_KEY

        # Reload config + pc_bridge + app cleanly against temp home
        for mod_name in ("pc_bridge", "app", "config", "store", "engine", "cdp"):
            sys.modules.pop(mod_name, None)

        import pc_bridge as pb_mod
        import app as app_mod

        self.pb = pb_mod
        self.app_mod = app_mod
        self.mgr = pb_mod.get_bridge_manager()
        self.client = ASGIClient(app_mod.app)
        self.admin_headers = {"Authorization": f"Bearer {ADMIN_KEY}"}

    def cleanup(self) -> None:
        try:
            self.pb.bridge_shutdown()
            self.pb._BRIDGE_MANAGER = None
        except Exception:
            pass
        for k, v in self._old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    async def setup_enabled_bridge(
        self,
        *,
        write_files: bool = False,
        run_commands: bool = False,
        agent_inbox: bool = True,
    ) -> str:
        """Enable bridge, allow self.allowed_dir, create & return a bridge token."""
        r = await self.client.patch(
            "/admin/bridge/config",
            json_body={
                "enabled": True,
                "allowed_dirs": [str(self.allowed_dir)],
                "permissions": {
                    "read_files": True,
                    "write_files": write_files,
                    "run_commands": run_commands,
                    "agent_inbox": agent_inbox,
                },
            },
            headers=self.admin_headers,
        )
        assert r.status_code == 200, r.text
        tok_res = await self.client.post(
            "/admin/bridge/tokens",
            json_body={"name": "pytest-client"},
            headers=self.admin_headers,
        )
        assert tok_res.status_code == 200, tok_res.text
        token = tok_res.json()["token"]
        assert token.startswith("m2g_br_")
        return token

    async def mcp_call(self, token: str, method: str, params: dict[str, Any] | None = None, req_id: int = 1) -> ASGIResponse:
        body: dict[str, Any] = {"jsonrpc": "2.0", "id": req_id, "method": method}
        if params is not None:
            body["params"] = params
        return await self.client.post(
            "/mcp/bridge",
            json_body=body,
            headers={"Authorization": f"Bearer {token}"},
        )

    async def mcp_tool(self, token: str, name: str, arguments: dict[str, Any], req_id: int = 1) -> tuple[bool, dict[str, Any]]:
        resp = await self.mcp_call(
            token,
            "tools/call",
            {"name": name, "arguments": arguments},
            req_id=req_id,
        )
        assert resp.status_code == 200, resp.text
        result = resp.json()["result"]
        payload = json.loads(result["content"][0]["text"])
        return bool(result.get("isError", False)), payload


@pytest.fixture
def env(tmp_path: Path):
    e = BridgeTestEnv(tmp_path)
    try:
        yield e
    finally:
        e.cleanup()


# ---------------------------------------------------------------------------
# 1. Path Traversal & Sensitive File Hard-Blocking
# ---------------------------------------------------------------------------


def test_path_traversal_and_sensitive_files_denied(env: BridgeTestEnv):
    async def _run():
        token = await env.setup_enabled_bridge(write_files=True)

        # Create normal file inside sandbox and secret file outside sandbox
        (env.allowed_dir / "hello.txt").write_text("line1\nline2\n", encoding="utf-8")
        (env.outside_dir / "secret_outside.txt").write_text("TOP SECRET", encoding="utf-8")

        # Create hard-blocked sensitive files INSIDE the allowed dir
        sensitive_names = [
            ".env",
            ".env.local",
            "accounts.json",
            "pc_bridge.json",
            "id_rsa",
            "cert.pem",
            "private.key",
            "session_cookies.json",
        ]
        for fname in sensitive_names:
            (env.allowed_dir / fname).write_text("SENSITIVE_DATA", encoding="utf-8")

        # Path traversal with `../` targeting outside_dir -> MUST be denied
        traversal_path = str(env.allowed_dir / ".." / "outside" / "secret_outside.txt")
        is_err, payload = await env.mcp_tool(token, "read_file", {"path": traversal_path})
        assert is_err is True
        assert "outside allowed directories" in payload["error"].lower()

        # Direct outside path -> MUST be denied
        is_err, payload = await env.mcp_tool(token, "read_file", {"path": str(env.outside_dir / "secret_outside.txt")})
        assert is_err is True
        assert "outside allowed directories" in payload["error"].lower()

        # Every sensitive file inside allowed_dir -> MUST be denied on read_file & write_file
        for fname in sensitive_names:
            fpath = str(env.allowed_dir / fname)
            is_err, payload = await env.mcp_tool(token, "read_file", {"path": fpath})
            assert is_err is True, f"read_file should block {fname}"
            assert "sensitive" in payload["error"].lower() or "hard-blocked" in payload["error"].lower()

            is_err_w, payload_w = await env.mcp_tool(
                token, "write_file", {"path": fpath, "content": "overwritten"}
            )
            assert is_err_w is True, f"write_file should block {fname}"
            assert "sensitive" in payload_w["error"].lower() or "hard-blocked" in payload_w["error"].lower()
            # File content must remain untouched
            assert (env.allowed_dir / fname).read_text(encoding="utf-8") == "SENSITIVE_DATA"

        # list_files must hide sensitive files and only show hello.txt
        is_err, listed = await env.mcp_tool(token, "list_files", {"path": str(env.allowed_dir), "glob": "*"})
        assert is_err is False
        returned_names = {item["name"] for item in listed["items"]}
        assert "hello.txt" in returned_names
        for fname in sensitive_names:
            assert fname not in returned_names, f"list_files leaked sensitive file {fname}"

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# 2. Strict Auth Isolation
# ---------------------------------------------------------------------------


def test_strict_auth_isolation(env: BridgeTestEnv):
    async def _run():
        token = await env.setup_enabled_bridge()
        bridge_headers = {"Authorization": f"Bearer {token}"}

        # Bridge token MUST NOT access /admin/*
        for admin_path in ("/admin/status", "/admin/bridge/status", "/admin/bridge/approvals", "/admin/bridge/audit"):
            r = await env.client.get(admin_path, headers=bridge_headers)
            assert r.status_code in (401, 403), f"Bridge token accessed {admin_path} ({r.status_code})"

        # Missing token on /mcp/bridge -> 401
        r_no_auth_get = await env.client.get("/mcp/bridge")
        assert r_no_auth_get.status_code == 401
        r_no_auth_post = await env.client.post("/mcp/bridge", json_body={"jsonrpc": "2.0", "id": 1, "method": "ping"})
        assert r_no_auth_post.status_code == 401

        # Invalid token on /mcp/bridge -> 401
        r_bad = await env.client.post(
            "/mcp/bridge",
            json_body={"jsonrpc": "2.0", "id": 1, "method": "ping"},
            headers={"Authorization": "Bearer m2g_br_invalidtoken123456"},
        )
        assert r_bad.status_code == 401

        # Admin key MUST NOT work on /mcp/bridge -> 401
        r_admin_on_mcp = await env.client.post(
            "/mcp/bridge",
            json_body={"jsonrpc": "2.0", "id": 1, "method": "ping"},
            headers=env.admin_headers,
        )
        assert r_admin_on_mcp.status_code == 401

        # Valid bridge token works on GET /mcp/bridge
        r_ok = await env.client.get("/mcp/bridge", headers=bridge_headers)
        assert r_ok.status_code == 200
        assert r_ok.json()["service"] == "muse2grid-pc-bridge"

        # Revoking token -> 401 immediately
        status = (await env.client.get("/admin/bridge/status", headers=env.admin_headers)).json()
        tok_id = status["tokens"][0]["id"]
        r_rev = await env.client.delete(f"/admin/bridge/tokens/{tok_id}", headers=env.admin_headers)
        assert r_rev.status_code == 200
        r_after_rev = await env.client.get("/mcp/bridge", headers=bridge_headers)
        assert r_after_rev.status_code == 401

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# 3. MCP JSON-RPC Flow (initialize, tools/list, read_file)
# ---------------------------------------------------------------------------


def test_mcp_jsonrpc_flow(env: BridgeTestEnv):
    async def _run():
        token = await env.setup_enabled_bridge()
        sample = env.allowed_dir / "notes.md"
        sample.write_text("alpha\nbeta\ngamma\ndelta\n", encoding="utf-8")

        # initialize
        r_init = await env.mcp_call(
            token,
            "initialize",
            {"protocolVersion": "2025-03-26", "clientInfo": {"name": "muse-test"}},
            req_id=1,
        )
        assert r_init.status_code == 200
        init_res = r_init.json()["result"]
        assert init_res["protocolVersion"] == "2025-03-26"
        assert init_res["serverInfo"]["name"] == "muse2grid-pc-bridge"

        # notifications/initialized -> 202 empty
        r_notif = await env.client.post(
            "/mcp/bridge",
            json_body={"jsonrpc": "2.0", "method": "notifications/initialized"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert r_notif.status_code == 202

        # tools/list
        r_list = await env.mcp_call(token, "tools/list", req_id=2)
        assert r_list.status_code == 200
        tools = r_list.json()["result"]["tools"]
        tool_names = {t["name"] for t in tools}
        assert tool_names == {
            "list_allowed_dirs",
            "list_files",
            "read_file",
            "write_file",
            "run_command",
            "dispatch_agent_task",
            "get_agent_task",
            "save_handoff",
            "load_handoff",
        }
        assert len(tools) == 9

        # list_allowed_dirs
        is_err, dirs_res = await env.mcp_tool(token, "list_allowed_dirs", {}, req_id=3)
        assert is_err is False
        assert len(dirs_res["allowed_dirs"]) == 1
        assert dirs_res["allowed_dirs"][0]["exists"] is True

        # read_file (slice lines 2..3)
        is_err, read_res = await env.mcp_tool(
            token,
            "read_file",
            {"path": str(sample), "start_line": 2, "max_lines": 2},
            req_id=4,
        )
        assert is_err is False
        assert read_res["start_line"] == 2
        assert read_res["end_line"] == 3
        assert read_res["total_lines"] == 4
        assert read_res["truncated"] is True
        assert read_res["content"] == "beta\ngamma\n"

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# 4. Live Approval Flow (Approve, Reject, Timed Grant)
# ---------------------------------------------------------------------------


def test_live_approval_flow_approve_and_reject(env: BridgeTestEnv):
    async def _run():
        token = await env.setup_enabled_bridge(write_files=True)
        target_ok = env.allowed_dir / "approved.txt"
        target_no = env.allowed_dir / "rejected.txt"

        # --- Case A: write_file blocks, then succeeds when approved ---
        write_task = asyncio.create_task(
            env.mcp_tool(token, "write_file", {"path": str(target_ok), "content": "hello approved"})
        )

        # Wait for pending approval to appear
        pending = []
        for _ in range(50):
            r = await env.client.get("/admin/bridge/approvals", headers=env.admin_headers)
            pending = r.json()["pending"]
            if pending:
                break
            await asyncio.sleep(0.01)

        assert len(pending) == 1
        req_id = pending[0]["id"]
        assert pending[0]["tool"] == "write_file"
        assert not write_task.done(), "write_file should block until operator decides"
        assert not target_ok.exists()

        # Approve via admin API
        r_dec = await env.client.post(
            f"/admin/bridge/approvals/{req_id}/decide",
            json_body={"decision": "approve", "timed_grant_minutes": 0},
            headers=env.admin_headers,
        )
        assert r_dec.status_code == 200
        assert r_dec.json()["decision"] == "approved"

        is_err, payload = await asyncio.wait_for(write_task, timeout=3.0)
        assert is_err is False
        assert payload["ok"] is True
        assert target_ok.read_text(encoding="utf-8") == "hello approved"

        # --- Case B: write_file blocks, then fails when rejected ---
        reject_task = asyncio.create_task(
            env.mcp_tool(token, "write_file", {"path": str(target_no), "content": "should not exist"})
        )

        pending = []
        for _ in range(50):
            r = await env.client.get("/admin/bridge/approvals", headers=env.admin_headers)
            pending = r.json()["pending"]
            if pending:
                break
            await asyncio.sleep(0.01)

        assert len(pending) == 1
        req_id_2 = pending[0]["id"]
        r_rej = await env.client.post(
            f"/admin/bridge/approvals/{req_id_2}/decide",
            json_body={"decision": "reject", "timed_grant_minutes": 0},
            headers=env.admin_headers,
        )
        assert r_rej.status_code == 200
        assert r_rej.json()["decision"] == "rejected"

        is_err_2, payload_2 = await asyncio.wait_for(reject_task, timeout=3.0)
        assert is_err_2 is True
        assert "rejected" in payload_2["error"].lower()
        assert not target_no.exists()

        # --- Case C: Timed grant auto-approves subsequent write_file ---
        tg_file1 = env.allowed_dir / "tg1.txt"
        tg_file2 = env.allowed_dir / "tg2.txt"
        t1 = asyncio.create_task(
            env.mcp_tool(token, "write_file", {"path": str(tg_file1), "content": "grant1"})
        )
        for _ in range(50):
            pending = (await env.client.get("/admin/bridge/approvals", headers=env.admin_headers)).json()["pending"]
            if pending:
                break
            await asyncio.sleep(0.01)
        assert len(pending) == 1
        r_tg = await env.client.post(
            f"/admin/bridge/approvals/{pending[0]['id']}/decide",
            json_body={"decision": "approve", "timed_grant_minutes": 5},
            headers=env.admin_headers,
        )
        assert r_tg.status_code == 200
        assert r_tg.json()["timed_grant_remaining_s"] > 200
        is_err_t1, _ = await asyncio.wait_for(t1, timeout=3.0)
        assert is_err_t1 is False

        # Second write_file should succeed immediately without blocking!
        is_err_t2, _ = await asyncio.wait_for(
            env.mcp_tool(token, "write_file", {"path": str(tg_file2), "content": "grant2"}),
            timeout=2.0,
        )
        assert is_err_t2 is False
        assert tg_file2.read_text(encoding="utf-8") == "grant2"

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# 5. L1 Emergency Kill Switch
# ---------------------------------------------------------------------------


def test_l1_emergency_kill_switch(env: BridgeTestEnv):
    async def _run():
        token = await env.setup_enabled_bridge(write_files=True)
        killed_target = env.allowed_dir / "killed.txt"

        # Start a pending write_file
        write_task = asyncio.create_task(
            env.mcp_tool(token, "write_file", {"path": str(killed_target), "content": "never written"})
        )

        pending = []
        for _ in range(50):
            pending = (await env.client.get("/admin/bridge/approvals", headers=env.admin_headers)).json()["pending"]
            if pending:
                break
            await asyncio.sleep(0.01)
        assert len(pending) == 1

        # Trigger L1 Emergency Kill Switch
        r_kill = await env.client.post("/admin/bridge/kill", headers=env.admin_headers)
        assert r_kill.status_code == 200
        kill_data = r_kill.json()
        assert kill_data["ok"] is True
        assert kill_data["enabled"] is False
        assert kill_data["tunnel_status"] == "stopped"
        assert kill_data["rejected_approvals"] == 1

        # Pending write_file must unblock with error & not write
        is_err, payload = await asyncio.wait_for(write_task, timeout=3.0)
        assert is_err is True
        assert "kill switch" in payload["error"].lower()
        assert not killed_target.exists()

        # Bridge is now disabled -> /mcp/bridge returns 403 even with valid token
        r_after = await env.mcp_call(token, "ping")
        assert r_after.status_code == 403

        # Status confirms enabled=False & 0 pending approvals
        st = (await env.client.get("/admin/bridge/status", headers=env.admin_headers)).json()
        assert st["enabled"] is False
        assert st["pending_approvals_count"] == 0

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# 6. Mobile /approval Page (404 when off, 200 HTML when on + PIN, session flow)
# ---------------------------------------------------------------------------


def test_mobile_approval_page_visibility_and_pin_flow(env: BridgeTestEnv):
    async def _run():
        # By default remote_approval_enabled=False -> /approval MUST return 404
        r_off = await env.client.get("/approval")
        assert r_off.status_code == 404

        # Enabling remote_approval_enabled without setting PIN -> 400
        r_no_pin = await env.client.patch(
            "/admin/bridge/config",
            json_body={"remote_approval_enabled": True},
            headers=env.admin_headers,
        )
        assert r_no_pin.status_code == 400

        # Setting short PIN (<4 chars) -> 400
        r_short_pin = await env.client.patch(
            "/admin/bridge/config",
            json_body={"approval_pin": "123"},
            headers=env.admin_headers,
        )
        assert r_short_pin.status_code == 400

        # Setting valid PIN + enabling remote approval -> /approval returns 200 HTML
        r_on = await env.client.patch(
            "/admin/bridge/config",
            json_body={"approval_pin": "987654", "remote_approval_enabled": True},
            headers=env.admin_headers,
        )
        assert r_on.status_code == 200
        assert r_on.json()["remote_approval_enabled"] is True
        assert r_on.json()["has_approval_pin"] is True

        r_html = await env.client.get("/approval")
        assert r_html.status_code == 200
        assert "text/html" in r_html.headers.get("content-type", "")
        assert "PC Bridge Approval" in r_html.text

        # Unauthenticated /approval/api/pending -> 401
        r_unauth = await env.client.get("/approval/api/pending")
        assert r_unauth.status_code == 401

        # Wrong PIN -> 401
        r_bad_pin = await env.client.post("/approval/login", json_body={"pin": "000000"})
        assert r_bad_pin.status_code == 401

        # Correct PIN -> 200 + sets HttpOnly cookie -> /approval/api/pending succeeds
        r_login = await env.client.post("/approval/login", json_body={"pin": "987654"})
        assert r_login.status_code == 200
        assert "m2g_approval_sid" in env.client.cookies

        r_pend = await env.client.get("/approval/api/pending")
        assert r_pend.status_code == 200
        assert "pending" in r_pend.json()

        # Clearing PIN disables remote approval and returns /approval to 404
        r_clear = await env.client.patch(
            "/admin/bridge/config",
            json_body={"approval_pin": ""},
            headers=env.admin_headers,
        )
        assert r_clear.status_code == 200
        assert r_clear.json()["remote_approval_enabled"] is False
        assert r_clear.json()["has_approval_pin"] is False

        r_gone = await env.client.get("/approval")
        assert r_gone.status_code == 404

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# 7. Agent Task Inbox & Audit Log
# ---------------------------------------------------------------------------


def test_agent_task_inbox_and_audit_log(env: BridgeTestEnv):
    async def _run():
        token = await env.setup_enabled_bridge(agent_inbox=True)

        # dispatch_agent_task requires live approval (never auto-approved by timed grant)
        disp_task = asyncio.create_task(
            env.mcp_tool(
                token,
                "dispatch_agent_task",
                {
                    "title": "Fix CSS alignment",
                    "instructions": "Align header buttons in admin UI",
                    "target_agent": "antigravity",
                    "workspace_dir": str(env.allowed_dir),
                },
            )
        )

        pending = []
        for _ in range(50):
            pending = (await env.client.get("/admin/bridge/approvals", headers=env.admin_headers)).json()["pending"]
            if pending:
                break
            await asyncio.sleep(0.01)
        assert len(pending) == 1
        assert pending[0]["tool"] == "dispatch_agent_task"

        await env.client.post(
            f"/admin/bridge/approvals/{pending[0]['id']}/decide",
            json_body={"decision": "approve", "timed_grant_minutes": 0},
            headers=env.admin_headers,
        )

        is_err, res = await asyncio.wait_for(disp_task, timeout=3.0)
        assert is_err is False
        task_id = res["task_id"]
        assert task_id.startswith("tsk_")

        # Admin lists and updates task
        tasks_list = (await env.client.get("/admin/bridge/tasks", headers=env.admin_headers)).json()["tasks"]
        assert any(t["id"] == task_id for t in tasks_list)

        r_upd = await env.client.patch(
            f"/admin/bridge/tasks/{task_id}",
            json_body={"status": "done", "result": "Aligned buttons", "diff_summary": "1 file changed"},
            headers=env.admin_headers,
        )
        assert r_upd.status_code == 200
        assert r_upd.json()["task"]["status"] == "done"

        # Remote client fetches updated task via get_agent_task
        is_err_g, task_data = await env.mcp_tool(token, "get_agent_task", {"task_id": task_id})
        assert is_err_g is False
        assert task_data["status"] == "done"
        assert task_data["result"] == "Aligned buttons"

        # Audit log recorded events
        audit_res = (await env.client.get("/admin/bridge/audit?limit=50", headers=env.admin_headers)).json()
        assert len(audit_res["entries"]) >= 4

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# 8. Cross-Account Session Handoff (save_handoff / load_handoff + Admin APIs)
# ---------------------------------------------------------------------------


def test_cross_account_session_handoff(env: BridgeTestEnv):
    async def _run():
        # Enable bridge & create Account #1 token
        tok1 = await env.setup_enabled_bridge()
        # Create a second token representing Account #2 (fresh Muse account after quota rotation)
        tok2_res = await env.client.post(
            "/admin/bridge/tokens",
            json_body={"name": "muse-account-2"},
            headers=env.admin_headers,
        )
        assert tok2_res.status_code == 200, tok2_res.text
        tok2 = tok2_res.json()["token"]
        assert tok2 != tok1

        # Account #1 saves a handoff snapshot (must NOT require interactive approval)
        is_err, saved = await asyncio.wait_for(
            env.mcp_tool(
                tok1,
                "save_handoff",
                {
                    "project_key": "muse2grid-v2.2",
                    "summary": "Finished PC Bridge tunnel + approval UI; 7/8 tests passing.",
                    "next_steps": "Run privacy audit and tag v2.2.0.",
                    "active_files": ["pc_bridge.py", "tests/test_pc_bridge.py"],
                },
            ),
            timeout=2.0,
        )
        assert is_err is False
        assert saved["ok"] is True
        assert saved["project_key"] == "muse2grid-v2.2"
        assert saved["saved_by"] == "pytest-client"
        assert (env.home_dir / "data" / "bridge_handoffs.json").is_file()

        # Account #2 loads the handoff and receives the exact saved context
        is_err_l, loaded = await env.mcp_tool(
            tok2,
            "load_handoff",
            {"project_key": "muse2grid-v2.2"},
        )
        assert is_err_l is False
        assert loaded["found"] is True
        assert loaded["project_key"] == "muse2grid-v2.2"
        assert loaded["summary"] == "Finished PC Bridge tunnel + approval UI; 7/8 tests passing."
        assert loaded["next_steps"] == "Run privacy audit and tag v2.2.0."
        assert loaded["active_files"] == ["pc_bridge.py", "tests/test_pc_bridge.py"]
        assert loaded["saved_by"] == "pytest-client"

        # Listing with '*' and missing key behavior
        is_err_star, listed = await env.mcp_tool(tok2, "load_handoff", {"project_key": "*"})
        assert is_err_star is False
        assert listed["listing"] is True
        assert "muse2grid-v2.2" in listed["available_keys"]

        is_err_miss, missing = await env.mcp_tool(tok2, "load_handoff", {"project_key": "nonexistent"})
        assert is_err_miss is False
        assert missing["found"] is False
        assert "muse2grid-v2.2" in missing["available_keys"]

        # Admin endpoints require admin auth (bridge token rejected)
        r_denied = await env.client.get("/admin/bridge/handoffs", headers={"Authorization": f"Bearer {tok2}"})
        assert r_denied.status_code in (401, 403)

        r_admin_list = await env.client.get("/admin/bridge/handoffs", headers=env.admin_headers)
        assert r_admin_list.status_code == 200
        handoffs = r_admin_list.json()["handoffs"]
        assert any(h["project_key"] == "muse2grid-v2.2" for h in handoffs)

        # Admin DELETE removes the handoff
        r_del = await env.client.delete("/admin/bridge/handoffs/muse2grid-v2.2", headers=env.admin_headers)
        assert r_del.status_code == 200
        assert r_del.json()["deleted"] is True

        is_err_after, after = await env.mcp_tool(tok2, "load_handoff", {"project_key": "muse2grid-v2.2"})
        assert is_err_after is False
        assert after["found"] is False

    asyncio.run(_run())


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))
