#!/usr/bin/env python3
"""Poll an existing Kaggle kernel without re-pushing, download outputs when finished."""
from __future__ import annotations

import argparse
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


def status_name(st) -> str:
    s = getattr(st, "status", st)
    return getattr(s, "name", str(s))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref", default="frmaxxen/lc0-cuda-build-test")
    ap.add_argument("--out-dir", default=r"D:\MAXXENCHESS\stage\kaggle_lc0_cuda_test")
    ap.add_argument("--interval", type=int, default=30)
    ap.add_argument("--hours", type=float, default=2.0)
    args = ap.parse_args()

    api = KaggleApi()
    api.authenticate()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    deadline = time.time() + args.hours * 3600.0
    i = 0
    final_status = "UNKNOWN"
    while time.time() < deadline:
        try:
            st = api.kernels_status(args.ref)
            status = status_name(st)
            fail = getattr(st, "failure_message", None)
            print(f"[{time.strftime('%H:%M:%S')}] [{i}] status={status}" + (f" failure={fail}" if fail else ""), flush=True)
            final_status = status
            if status in ("COMPLETE", "ERROR", "CANCEL_ACKNOWLEDGED", "CANCEL_REQUESTED"):
                break
        except Exception as e:
            print(f"[{time.strftime('%H:%M:%S')}] [{i}] status error: {e!r}", flush=True)
        i += 1
        time.sleep(args.interval)

    try:
        files, status = api.kernels_output(args.ref, path=str(out_dir), force=True)
        print(f"OUTPUT_FILES {files} status={status}", flush=True)
    except Exception as e:
        print(f"OUTPUT_ERROR: {e!r}", flush=True)
    try:
        logs = api.kernels_logs(args.ref)
        (out_dir / "kaggle_logs.txt").write_text(str(logs), encoding="utf-8")
        print("=== LOGS_TAIL ===", flush=True)
        print(str(logs)[-4000:], flush=True)
    except Exception as e:
        print(f"LOGS_ERROR: {e!r}", flush=True)

    res_path = out_dir / "lc0_cuda_result.json"
    if res_path.is_file():
        txt = res_path.read_text(encoding="utf-8")
        print("=== RESULT JSON ===", flush=True)
        print(txt, flush=True)
        try:
            return 0 if json.loads(txt).get("success") else 2
        except Exception:
            return 2
    print(f"NO RESULT JSON (final status={final_status})", flush=True)
    return 3


if __name__ == "__main__":
    raise SystemExit(main())
