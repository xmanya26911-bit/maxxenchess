#!/usr/bin/env python3
"""Local stdio-to-HTTP bridge for Google's official colab-mcp server.

Spawns `uvx --from git+https://github.com/googlecolab/colab-mcp colab-mcp`,
initializes MCP, optionally invokes `open_colab_browser_connection` (which opens
the Colab browser tab with the local MCP proxy token), and exposes a
localhost-only JSON endpoint so tool calls can be forwarded across turns while
the same Colab WebSocket session remains connected.

Endpoints (127.0.0.1 only):
  GET  /status  -> bridge state and currently exposed tool names
  POST /rpc     -> {"method": "...", "params": {...}, "timeout": 180}
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

DEFAULT_LOG_DIR = Path(r"D:\MAXXENCHESS\stage\colab_mcp_logs")
DEFAULT_PORT = 18765
COLAB_MCP_ARGS = [
    "--from",
    "git+https://github.com/googlecolab/colab-mcp",
    "colab-mcp",
]


class ColabBridge:
    def __init__(self, port: int, log_dir: Path):
        self.port = port
        self.log_dir = log_dir
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.proc: subprocess.Popen | None = None
        self.cv = threading.Condition()
        self.pending: dict[int, dict] = {}
        self.next_id = 0
        self.notifications: list[dict] = []
        self.tools: list[dict] = []
        self.connected = False
        self.ready = threading.Event()
        self.init_error: str | None = None
        self._stderr_fh = None

    def log(self, msg: str) -> None:
        line = f"[{time.strftime('%H:%M:%S')}] {msg}"
        print(line, flush=True)
        try:
            with (self.log_dir / "bridge.log").open("a", encoding="utf-8") as f:
                f.write(line + "\n")
        except Exception:
            pass

    def start(self) -> None:
        cmd = ["uvx", *COLAB_MCP_ARGS, "--log", str(self.log_dir)]
        env = os.environ.copy()
        env["DO_NOT_TRACK"] = "1"
        env["PYTHONUNBUFFERED"] = "1"
        self._stderr_fh = (self.log_dir / "server_stderr.log").open("a", encoding="utf-8", errors="replace")
        self.proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=self._stderr_fh,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            env=env,
        )
        threading.Thread(target=self._reader, daemon=True).start()
        self.log("spawned colab-mcp pid=%s" % self.proc.pid)

    def _reader(self) -> None:
        assert self.proc is not None and self.proc.stdout is not None
        for raw in self.proc.stdout:
            line = raw.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except Exception:
                continue
            if isinstance(msg, dict) and "id" in msg and ("result" in msg or "error" in msg):
                with self.cv:
                    self.pending[msg["id"]] = msg
                    self.cv.notify_all()
            else:
                with self.cv:
                    self.notifications.append(msg)
                    self.cv.notify_all()
                if isinstance(msg, dict) and msg.get("method") == "notifications/tools/list_changed":
                    threading.Thread(target=self.refresh_tools, daemon=True).start()

    def _send(self, obj: dict) -> None:
        if self.proc is None or self.proc.stdin is None:
            raise RuntimeError("colab-mcp not started")
        self.proc.stdin.write(json.dumps(obj) + "\n")
        self.proc.stdin.flush()

    def notify(self, method: str, params: dict | None = None) -> None:
        obj = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            obj["params"] = params
        self._send(obj)

    def rpc(self, method: str, params: dict | None = None, timeout: float = 180.0) -> dict:
        with self.cv:
            self.next_id += 1
            rid = self.next_id
        self._send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}})
        deadline = time.time() + timeout
        with self.cv:
            while rid not in self.pending and time.time() < deadline:
                self.cv.wait(min(0.5, max(0.01, deadline - time.time())))
            msg = self.pending.pop(rid, None)
        if msg is None:
            return {"jsonrpc": "2.0", "id": rid, "error": {"message": f"timeout waiting for {method}"}}
        return msg

    def initialize(self) -> None:
        init = self.rpc(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "maxxen-colab-bridge", "version": "1.0"},
            },
            timeout=240.0,
        )
        if "error" in init:
            self.init_error = json.dumps(init["error"])
            self.ready.set()
            raise RuntimeError(f"initialize failed: {self.init_error}")
        self.notify("notifications/initialized")
        self.refresh_tools()
        self.ready.set()

    def refresh_tools(self) -> list[str]:
        r = self.rpc("tools/list", {}, timeout=60.0)
        tools = r.get("result", {}).get("tools", [])
        if isinstance(tools, list):
            self.tools = tools
            names = [str(t.get("name", "")) for t in tools if isinstance(t, dict)]
            self.connected = any(n != "open_colab_browser_connection" for n in names)
            try:
                (self.log_dir / "tools_cache.json").write_text(
                    json.dumps({"connected": self.connected, "tools": tools}, indent=2),
                    encoding="utf-8",
                )
            except Exception:
                pass
            self.log(f"tools refreshed n={len(names)} connected={self.connected} names={names[:20]}")
            return names
        return []

    def status(self) -> dict:
        return {
            "ok": self.proc is not None and self.proc.poll() is None,
            "pid": self.proc.pid if self.proc is not None else None,
            "ready": self.ready.is_set(),
            "connected": self.connected,
            "tools": [str(t.get("name", "")) for t in self.tools],
            "notifications_tail": self.notifications[-10:],
            "log_dir": str(self.log_dir),
            "init_error": self.init_error,
        }


def make_handler(bridge: ColabBridge):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            return

        def _json(self, code: int, obj: dict) -> None:
            data = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path.split("?")[0] == "/status":
                if not bridge.ready.wait(timeout=300):
                    self._json(503, {"ok": False, "error": "bridge not ready"})
                    return
                self._json(200, bridge.status())
            else:
                self._json(404, {"error": "not found"})

        def do_POST(self):
            if self.path.split("?")[0] != "/rpc":
                self._json(404, {"error": "not found"})
                return
            length = int(self.headers.get("Content-Length", "0") or 0)
            try:
                req = json.loads(self.rfile.read(length).decode("utf-8"))
            except Exception as exc:
                self._json(400, {"error": f"bad json: {exc}"})
                return
            if not bridge.ready.wait(timeout=300):
                self._json(503, {"ok": False, "error": "bridge not ready"})
                return
            method = req.get("method", "")
            params = req.get("params") or {}
            timeout = float(req.get("timeout", 180.0))
            if method == "tools/call" and params.get("name") == "open_colab_browser_connection":
                timeout = max(timeout, 90.0)
            resp = bridge.rpc(method, params, timeout=timeout)
            if method == "tools/list":
                try:
                    bridge.refresh_tools()
                except Exception:
                    pass
            self._json(200, resp)

    return Handler


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--log-dir", default=str(DEFAULT_LOG_DIR))
    ap.add_argument("--no-auto-open", action="store_true")
    args = ap.parse_args()

    log_dir = Path(args.log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)
    bridge = ColabBridge(args.port, log_dir)
    bridge.start()

    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(bridge))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    bridge.log(f"http control listening on http://127.0.0.1:{args.port}")

    try:
        bridge.initialize()
    except Exception as exc:
        bridge.log(f"initialize error: {exc}")
        return 1

    if not args.no_auto_open:
        def open_conn():
            bridge.log("invoking open_colab_browser_connection (opens Colab browser tab)")
            resp = bridge.rpc("tools/call", {"name": "open_colab_browser_connection", "arguments": {}}, timeout=100.0)
            bridge.log("open_colab_browser_connection result: " + json.dumps(resp)[:400])
            bridge.refresh_tools()
        threading.Thread(target=open_conn, daemon=True).start()

    while True:
        time.sleep(5)
        if bridge.proc is not None and bridge.proc.poll() is not None:
            bridge.log(f"colab-mcp exited rc={bridge.proc.returncode}")
            return 1


if __name__ == "__main__":
    raise SystemExit(main())
