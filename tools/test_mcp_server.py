"""End-to-end verification suite for Muse2Grid MCP server over real Stdio transport."""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import mcp_server  # noqa: E402


def _run_unit_checks() -> None:
    # 1. Multi-image save_path numbering
    p1 = mcp_server._resolve_target_path(r"C:\tmp\hero.png", "orig.png", index=1, total=3)
    p2 = mcp_server._resolve_target_path(r"C:\tmp\hero.png", "orig.png", index=2, total=3)
    assert p1.name == "hero_1.png" and p2.name == "hero_2.png", (p1, p2)

    # 2. 401 classification: API key vs upstream MuseAuthError
    e_key = mcp_server._classify_http_error(401, "Invalid or missing API key (provide x-api-key or Authorization: Bearer)")
    e_acc = mcp_server._classify_http_error(401, "Muse cookie expired / login required")
    assert e_key["code"] == "api_key_invalid" and e_key["retryable"] is False
    assert e_acc["code"] == "account_cookie_expired" and e_acc["retryable"] is False

    # 3. Refusal vs busy classification
    e_ref = mcp_server._classify_http_error(502, "MuseModelRefusalError: policy violation")
    e_ref_zh = mcp_server._classify_http_error(502, "Model did not generate media, returned text only: policy refusal")
    e_bsy = mcp_server._classify_http_error(503, "MuseServiceBusyError: service overload")
    assert e_ref["code"] == "content_refused" and e_ref["retryable"] is False
    assert e_ref_zh["code"] == "content_refused" and e_ref_zh["retryable"] is False
    assert e_bsy["code"] == "service_busy" and e_bsy["retryable"] is True

    # 4. PNG header dimension parsing (1x2 minimal valid PNG header)
    with tempfile.TemporaryDirectory() as td:
        png_path = Path(td) / "tiny.png"
        # PNG signature + IHDR chunk (width=320, height=240)
        png_path.write_bytes(
            b"\x89PNG\r\n\x1a\n"
            + b"\x00\x00\x00\x0dIHDR"
            + (320).to_bytes(4, "big")
            + (240).to_bytes(4, "big")
            + b"\x08\x02\x00\x00\x00"
        )
        w, h = mcp_server._parse_image_dimensions(png_path)
        assert (w, h) == (320, 240), (w, h)

        # 5. Binary rejection in _read_text_inputs
        bin_path = Path(td) / "bin.dat"
        bin_path.write_bytes(b"\x00\x01\x02binary")
        _, berr = mcp_server._read_text_inputs([str(bin_path)])
        assert berr and "Binary" in berr

        # 6. Pending task remember/pop persistence
        orig_pending = mcp_server.PENDING_TASKS_FILE
        try:
            mcp_server.PENDING_TASKS_FILE = Path(td) / "pending.json"
            mcp_server._remember_task("t_123", "video", r"C:\out\v.mp4", 1, 1)
            popped = mcp_server._pop_task("t_123")
            assert popped and popped["save_path"] == r"C:\out\v.mp4"
            assert mcp_server._pop_task("t_123") is None
        finally:
            mcp_server.PENDING_TASKS_FILE = orig_pending

    print("UNIT_CHECKS_OK")


async def _run_stdio_checks() -> None:
    python_exe = str(ROOT / ".venv" / "Scripts" / "python.exe")
    server_script = str(ROOT / "mcp_server.py")

    # Preserve Windows SystemRoot/PATH in child env!
    env = {
        **os.environ,
        "MUSE2API_URL": "http://127.0.0.1:18610",
        "MUSE2API_HOME": str(ROOT),
        "PYTHONUTF8": "1",
        "PYTHONUNBUFFERED": "1",
        "NO_PROXY": "127.0.0.1,localhost,::1",
    }

    params = StdioServerParameters(command=python_exe, args=["-u", server_script], env=env)
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            init = await session.initialize()
            assert init.instructions and "save_path" in init.instructions, "Missing FastMCP instructions"

            tools_res = await session.list_tools()
            names = [t.name for t in tools_res.tools]
            expected = ["muse_status", "muse_chat", "muse_image", "muse_video", "muse_task"]
            assert names == expected, f"Unexpected tools: {names}"

            schema_chars = sum(len(json.dumps(t.inputSchema, ensure_ascii=False)) + len(t.description or "") for t in tools_res.tools)
            print(f"TOOLS_OK: {names} (total_schema_chars={schema_chars})")

            # 1. Live muse_status
            st_res = await session.call_tool("muse_status", {})
            st_text = st_res.content[0].text
            st_json = json.loads(st_text)
            assert st_json.get("ok") is True, st_json
            assert "accounts" not in st_json, "Must never dump raw accounts array"
            assert len(st_text) < 350, f"muse_status too verbose: {len(st_text)} chars"
            print(f"STATUS_OK ({len(st_text)} chars): {st_text}")

            # 2. Live muse_chat with input_paths + save_path (disk-first)
            with tempfile.TemporaryDirectory() as td:
                in_file = Path(td) / "sample.txt"
                in_file.write_text("MUSE_MCP_VERIFY_TOKEN_42", encoding="utf-8")
                out_file = Path(td) / "reply.txt"
                ch_res = await session.call_tool(
                    "muse_chat",
                    {
                        "prompt": "Read the attached file and reply with ONLY the exact token string inside it.",
                        "input_paths": [str(in_file)],
                        "save_path": str(out_file),
                    },
                )
                ch_text = ch_res.content[0].text
                ch_json = json.loads(ch_text)
                assert ch_json.get("ok") is True, ch_json
                assert Path(ch_json["saved_path"]).is_file(), ch_json
                saved_content = Path(ch_json["saved_path"]).read_text(encoding="utf-8")
                print(f"CHAT_DISK_FIRST_OK ({len(ch_text)} chars returned): preview={ch_json.get('preview')!r} | saved={saved_content.strip()!r}")

                # 2b. Live streaming async handoff: wait_seconds=0 -> muse_task(kind='chat')
                ch2_res = await session.call_tool(
                    "muse_chat",
                    {"prompt": "Reply with ONLY the word STREAM_OK", "wait_seconds": 0},
                )
                ch2_json = json.loads(ch2_res.content[0].text)
                if ch2_json.get("status") != "completed":
                    tid = ch2_json["items"][0]["task_id"]
                    assert tid.startswith("ch_"), ch2_json
                    poll_res = await session.call_tool(
                        "muse_task",
                        {"task_ids": tid, "kind": "chat", "wait_seconds": 45},
                    )
                    poll_json = json.loads(poll_res.content[0].text)
                    assert poll_json.get("ok") is True and poll_json.get("status") == "completed", poll_json
                    print(f"CHAT_STREAM_HANDOFF_OK: tid={tid} content={poll_json.get('content')!r}")
                else:
                    print(f"CHAT_STREAM_HANDOFF_OK (instant): {ch2_json}")

    # 3. Offline server test (retryable: false)
    offline_env = {**env, "MUSE2API_URL": "http://127.0.0.1:18699"}
    off_params = StdioServerParameters(command=python_exe, args=["-u", server_script], env=offline_env)
    async with stdio_client(off_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            off_res = await session.call_tool("muse_status", {})
            off_json = json.loads(off_res.content[0].text)
            assert off_json.get("ok") is False
            assert off_json.get("code") == "server_offline"
            assert off_json.get("retryable") is False
            print(f"OFFLINE_FAILFAST_OK: {off_json}")


if __name__ == "__main__":
    _run_unit_checks()
    asyncio.run(_run_stdio_checks())
    print("ALL_MCP_TESTS_PASSED")
