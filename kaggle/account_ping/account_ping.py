import json
import os
import platform
import sys
import time
from pathlib import Path

out = {
    "ping": "ok",
    "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    "python": sys.version,
    "platform": platform.platform(),
    "cwd": os.getcwd(),
    "gpu_env": bool(os.environ.get("CUDA_VISIBLE_DEVICES")),
}
Path("/kaggle/working").mkdir(parents=True, exist_ok=True)
Path("/kaggle/working/ping_result.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
print("PING_OK", json.dumps(out), flush=True)
