#!/usr/bin/env python3
"""CLI client for the local colab_mcp_bridge HTTP endpoint (127.0.0.1:18765)."""
from __future__ import annotations

import argparse
import json
import sys
import urllib.request

BRIDGE = "http://127.0.0.1:18765"


def post(path: str, payload: dict, timeout: float = 200.0) -> dict:
    req = urllib.request.Request(
        BRIDGE + path,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout + 30) as r:
        return json.loads(r.read().decode("utf-8"))


def get_status() -> dict:
    with urllib.request.urlopen(BRIDGE + "/status", timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def call_tool(name: str, arguments: dict | None = None, timeout: float = 200.0) -> dict:
    return post(
        "/rpc",
        {"method": "tools/call", "params": {"name": name, "arguments": arguments or {}}, "timeout": timeout},
        timeout=timeout,
    )


def print_result(resp: dict) -> int:
    print(json.dumps(resp, indent=2, ensure_ascii=False), flush=True)
    if "error" in resp:
        return 1
    res = resp.get("result", {})
    if isinstance(res, dict) and res.get("isError"):
        return 2
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")

    p = sub.add_parser("get-cells")
    p.add_argument("--start", type=int, default=None)
    p.add_argument("--end", type=int, default=None)
    p.add_argument("--outputs", action="store_true")

    p = sub.add_parser("add-code")
    p.add_argument("--index", type=int, required=True)
    p.add_argument("--code", default=None)
    p.add_argument("--code-file", default=None)

    p = sub.add_parser("update-cell")
    p.add_argument("--cell-id", required=True)
    p.add_argument("--code", default=None)
    p.add_argument("--code-file", default=None)

    p = sub.add_parser("run-cell")
    p.add_argument("--cell-id", required=True)
    p.add_argument("--timeout", type=float, default=300.0)

    p = sub.add_parser("call")
    p.add_argument("--tool", required=True)
    p.add_argument("--args-json", default="{}")
    p.add_argument("--timeout", type=float, default=300.0)

    args = ap.parse_args()
    if args.cmd == "status":
        print(json.dumps(get_status(), indent=2), flush=True)
        return 0
    if args.cmd == "get-cells":
        a: dict = {}
        if args.start is not None:
            a["cellIndexStart"] = args.start
        if args.end is not None:
            a["cellIndexEnd"] = args.end
        a["includeOutputs"] = bool(args.outputs)
        return print_result(call_tool("get_cells", a, timeout=60))
    if args.cmd == "add-code":
        code = args.code if args.code is not None else open(args.code_file, encoding="utf-8").read()
        return print_result(call_tool("add_code_cell", {"cellIndex": args.index, "language": "python", "code": code}, timeout=60))
    if args.cmd == "update-cell":
        code = args.code if args.code is not None else open(args.code_file, encoding="utf-8").read()
        return print_result(call_tool("update_cell", {"cellId": args.cell_id, "content": code}, timeout=60))
    if args.cmd == "run-cell":
        return print_result(call_tool("run_code_cell", {"cellId": args.cell_id}, timeout=args.timeout))
    if args.cmd == "call":
        return print_result(call_tool(args.tool, json.loads(args.args_json), timeout=args.timeout))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
