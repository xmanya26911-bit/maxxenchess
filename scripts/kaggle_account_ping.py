#!/usr/bin/env python3
"""Push and poll a tiny CPU Kaggle kernel to diagnose whether frmaxxen can launch sessions."""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

os.environ["USERPROFILE"] = r"C:\Users\xmany"
os.environ["HOME"] = r"C:\Users\xmany"
os.environ.pop("KAGGLE_CONFIG_DIR", None)
sys.path.insert(0, r"D:\MAXXENCHESS\tools\pylibs")

from kaggle.api.kaggle_api_extended import KaggleApi  # noqa: E402

KERNEL_DIR = Path(r"D:\MAXXENCHESS\kaggle\account_ping")
REF = "frmaxxen/maxxen-account-ping"
OUT_DIR = Path(r"D:\MAXXENCHESS\stage\kaggle_account_ping")


def status_name(st) -> str:
    s = getattr(st, "status", st)
    return getattr(s, "name", str(s))


def main() -> int:
    api = KaggleApi()
    api.authenticate()
    print(f"user={api.config_values.get('username')} method={api.config_values.get('auth_method')}", flush=True)
    try:
        resp = api.kernels_push(str(KERNEL_DIR))
        print(f"PUSH ref={getattr(resp,'ref',None)} url={getattr(resp,'url',None)} v={getattr(resp,'version_number',None)} err={getattr(resp,'error',None)}", flush=True)
        if getattr(resp, "error", None):
            return 2
    except Exception as e:
        print("PUSH_ERROR", repr(e), flush=True)
        return 1
    final = "UNKNOWN"
    for i in range(24):  # 4 minutes
        time.sleep(10 if i else 5)
        try:
            st = api.kernels_status(REF)
            final = status_name(st)
            print(f"[{i}] {final}", flush=True)
            if final in ("COMPLETE", "ERROR", "CANCEL_ACKNOWLEDGED", "CANCEL_REQUESTED"):
                break
        except Exception as e:
            print(f"[{i}] status_err {e!r}", flush=True)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    try:
        files, status = api.kernels_output(REF, path=str(OUT_DIR), force=True)
        print("OUTPUT", files, status, flush=True)
    except Exception as e:
        print("OUTPUT_ERR", repr(e), flush=True)
    try:
        logs = api.kernels_logs(REF)
        print("LOGS_TAIL", str(logs)[-1500:], flush=True)
    except Exception as e:
        print("LOGS_ERR", repr(e), flush=True)
    p = OUT_DIR / "ping_result.json"
    if p.is_file():
        print("PING_RESULT", p.read_text(encoding="utf-8"), flush=True)
    print(f"FINAL_STATUS={final}", flush=True)
    return 0 if final == "COMPLETE" else 3


if __name__ == "__main__":
    raise SystemExit(main())
