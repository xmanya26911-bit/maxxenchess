#!/usr/bin/env python3
"""Push the Lc0 CUDA Kaggle test kernel under frmaxxen and poll status using Kaggle v2 API."""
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

KERNEL_DIR = Path(r"D:\MAXXENCHESS\kaggle\lc0_cuda_test")
REF = "frmaxxen/lc0-cuda-build-test"
OUT_DIR = Path(r"D:\MAXXENCHESS\stage\kaggle_lc0_cuda_test")


def status_name(st) -> str:
    s = getattr(st, "status", st)
    return getattr(s, "name", str(s))


def main() -> int:
    api = KaggleApi()
    api.authenticate()
    print(f"Kaggle user={api.config_values.get('username')} method={api.config_values.get('auth_method')} pushing {REF}...", flush=True)
    try:
        resp = api.kernels_push(str(KERNEL_DIR))
        print(
            f"PUSH_RESPONSE ref={getattr(resp,'ref',None)} url={getattr(resp,'url',None)} "
            f"version={getattr(resp,'version_number',None)} error={getattr(resp,'error',None)}",
            flush=True,
        )
        err = getattr(resp, "error", None)
        if err:
            print(f"PUSH_REJECTED: {err}", flush=True)
            return 2
    except Exception as e:
        print(f"PUSH_ERROR: {e!r}", flush=True)
        return 1

    last_status = None
    for i in range(90):  # up to 30 minutes
        time.sleep(20 if i else 8)
        try:
            st = api.kernels_status(REF)
            status = status_name(st)
            fail = getattr(st, "failure_message", None)
            print(f"[{i}] status={status}" + (f" failure={fail}" if fail else ""), flush=True)
            last_status = status
            if status in ("COMPLETE", "ERROR", "CANCEL_ACKNOWLEDGED", "CANCEL_REQUESTED"):
                break
        except Exception as e:
            print(f"[{i}] status error: {e!r}", flush=True)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    try:
        files, status = api.kernels_output(REF, path=str(OUT_DIR), force=True)
        print(f"OUTPUT_FILES {files}", flush=True)
    except Exception as e:
        print(f"OUTPUT_ERROR: {e!r}", flush=True)
    try:
        logs = api.kernels_logs(REF)
        print("=== LOGS_TAIL ===", flush=True)
        print(str(logs)[-4000:], flush=True)
    except Exception as e:
        print(f"LOGS_ERROR: {e!r}", flush=True)

    res_path = OUT_DIR / "lc0_cuda_result.json"
    if res_path.is_file():
        txt = res_path.read_text(encoding="utf-8")
        print("=== RESULT JSON ===", flush=True)
        print(txt, flush=True)
        try:
            return 0 if json.loads(txt).get("success") else 2
        except Exception:
            return 2
    print("NO RESULT JSON", flush=True)
    return 3


if __name__ == "__main__":
    raise SystemExit(main())
