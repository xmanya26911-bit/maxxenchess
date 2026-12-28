#!/usr/bin/env python3
"""Push the Lc0 CUDA Kaggle test kernel using the legacy maxxenchess Kaggle API client and poll status."""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("PYTHONPATH", r"D:\MAXXENCHESS\tools\pylibs_legacy")
os.environ.setdefault("KAGGLE_CONFIG_DIR", r"D:\MAXXENCHESS\tools\kaggle_cfg")
sys.path.insert(0, r"D:\MAXXENCHESS\tools\pylibs_legacy")

from kaggle.api.kaggle_api_extended import KaggleApi  # noqa: E402

KERNEL_DIR = Path(r"D:\MAXXENCHESS\kaggle\lc0_cuda_test")
REF = "maxxenchess/lc0-cuda-build-test"
OUT_DIR = Path(r"D:\MAXXENCHESS\stage\kaggle_lc0_cuda_test")


def main() -> int:
    api = KaggleApi()
    api.authenticate()
    print(f"Kaggle user={api.config_values.get('username')} pushing {REF}...", flush=True)
    try:
        api.kernels_push(str(KERNEL_DIR))
        print("PUSH_OK", flush=True)
    except Exception as e:
        print(f"PUSH_ERROR: {e}", flush=True)
        return 1

    last_status = None
    for i in range(90):  # up to 45 min
        time.sleep(20 if i else 5)
        try:
            st = api.kernels_status(REF)
            status = getattr(st, "status", None) or str(st)
            print(f"[{i}] status={status}", flush=True)
            last_status = status
            if status not in ("running", "queued", "pending", "KernelWorkerStatus.RUNNING", "KernelWorkerStatus.QUEUED"):
                break
        except Exception as e:
            print(f"[{i}] status error: {e}", flush=True)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    try:
        files, _ = api.kernels_output(REF, path=str(OUT_DIR), force=True)
        print("OUTPUT_FILES", files, flush=True)
    except Exception as e:
        print(f"OUTPUT_ERROR: {e}", flush=True)
    try:
        r = api.kernels_logs(REF)
        print("LOGS_TAIL:", str(r)[-3000:], flush=True)
    except Exception as e:
        print(f"LOGS_ERROR: {e}", flush=True)

    res_path = OUT_DIR / "lc0_cuda_result.json"
    if res_path.is_file():
        print("=== RESULT JSON ===", flush=True)
        print(res_path.read_text(encoding="utf-8"), flush=True)
        return 0 if json.loads(res_path.read_text(encoding="utf-8")).get("success") else 2
    print("NO RESULT JSON", flush=True)
    return 3


if __name__ == "__main__":
    raise SystemExit(main())
