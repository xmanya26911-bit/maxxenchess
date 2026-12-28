#!/usr/bin/env python3
"""Push a Kaggle kernel folder under frmaxxen, poll status, and download output files."""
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
    ap.add_argument("--kernel-dir", required=True)
    ap.add_argument("--ref", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--interval", type=int, default=20)
    ap.add_argument("--max-minutes", type=float, default=20.0)
    ap.add_argument("--no-push", action="store_true")
    args = ap.parse_args()

    api = KaggleApi()
    api.authenticate()
    print(f"user={api.config_values.get('username')} method={api.config_values.get('auth_method')} ref={args.ref}", flush=True)
    if not args.no_push:
        try:
            resp = api.kernels_push(args.kernel_dir)
            print(
                f"PUSH ref={getattr(resp,'ref',None)} url={getattr(resp,'url',None)} "
                f"v={getattr(resp,'version_number',None)} err={getattr(resp,'error',None)} "
                f"invalid_datasets={getattr(resp,'invalid_dataset_sources',None)}",
                flush=True,
            )
            if getattr(resp, "error", None):
                return 2
        except Exception as e:
            print("PUSH_ERROR", repr(e), flush=True)
            return 1

    deadline = time.time() + args.max_minutes * 60.0
    final = "UNKNOWN"
    i = 0
    last = None
    while time.time() < deadline:
        time.sleep(args.interval if i else 5)
        try:
            st = api.kernels_status(args.ref)
            final = status_name(st)
            fail = getattr(st, "failure_message", None)
            line = f"[{time.strftime('%H:%M:%S')}] [{i}] {final}" + (f" failure={fail}" if fail else "")
            if line.split("] ", 2)[-1] != last or i % 5 == 0:
                print(line, flush=True)
            last = line.split("] ", 2)[-1]
            if final in ("COMPLETE", "ERROR", "CANCEL_ACKNOWLEDGED", "CANCEL_REQUESTED"):
                break
        except Exception as e:
            print(f"[{i}] status_err {e!r}", flush=True)
        i += 1

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        files, status = api.kernels_output(args.ref, path=str(out_dir), force=True)
        print("OUTPUT_FILES", files, status, flush=True)
    except Exception as e:
        print("OUTPUT_ERR", repr(e), flush=True)
    try:
        logs = api.kernels_logs(args.ref)
        (out_dir / "kaggle_logs.txt").write_text(str(logs), encoding="utf-8")
        print("LOGS_TAIL", str(logs)[-3000:], flush=True)
    except Exception as e:
        print("LOGS_ERR", repr(e), flush=True)
    print(f"FINAL_STATUS={final}", flush=True)
    return 0 if final == "COMPLETE" else 3


if __name__ == "__main__":
    raise SystemExit(main())
