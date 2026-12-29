#!/usr/bin/env python3
"""Helper for GPU SPRT v4 promoted-model updates (dataset asset + expected ranker SHA).

Never modifies protected repo files (models/maxxen1.0.0.ranker, config/, src/).
- Computes/validates ranker SHA-256.
- Updates stage/m5_sprt/gpu_kernel_maxxen_vs_lc0_v4/gpu_sprt.py JOB_SPEC["expected_ranker_sha256"].
- Optionally stages a promoted ranker into the Kaggle dataset folder as maxxen1.0.0.ranker
  and (with --push-dataset) creates a new version of frmaxxen/maxxen-assets via Kaggle API.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
V4_KERNEL = ROOT / "stage" / "m5_sprt" / "gpu_kernel_maxxen_vs_lc0_v4" / "gpu_sprt.py"
DEFAULT_DATASET_DIR = ROOT / "stage" / "colab_cuda_m5" / "kaggle_assets_bt4"
DATASET_REF = "frmaxxen/maxxen-assets"


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def get_expected_sha() -> str | None:
    txt = V4_KERNEL.read_text(encoding="utf-8")
    m = re.search(r'"expected_ranker_sha256"\s*:\s*"([0-9a-f]{64})"', txt)
    return m.group(1) if m else None


def set_expected_sha(hex_sha: str) -> None:
    hex_sha = hex_sha.strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", hex_sha):
        raise SystemExit(f"invalid sha256: {hex_sha}")
    txt = V4_KERNEL.read_text(encoding="utf-8")
    out, n = re.subn(
        r'("expected_ranker_sha256"\s*:\s*")[0-9a-f]{64}(")',
        lambda m: m.group(1) + hex_sha + m.group(2),
        txt,
        count=1,
    )
    if n != 1:
        raise SystemExit("could not locate expected_ranker_sha256 in v4 gpu_sprt.py")
    V4_KERNEL.write_text(out, encoding="utf-8")
    r = subprocess.run([sys.executable, "-m", "py_compile", str(V4_KERNEL)], capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"py_compile failed after update: {r.stderr}")
    print(f"UPDATED {V4_KERNEL} expected_ranker_sha256={hex_sha} (py_compile OK)")


def kaggle_api():
    os.environ["USERPROFILE"] = r"C:\Users\xmany"
    os.environ["HOME"] = r"C:\Users\xmany"
    os.environ.pop("KAGGLE_CONFIG_DIR", None)
    sys.path.insert(0, str(ROOT / "tools" / "pylibs"))
    from kaggle.api.kaggle_api_extended import KaggleApi  # type: ignore
    api = KaggleApi()
    api.authenticate()
    return api


def stage_ranker(src: Path, dataset_dir: Path) -> str:
    if not src.is_file():
        raise SystemExit(f"ranker file not found: {src}")
    src_sha = sha256(src)
    if not dataset_dir.exists() or not (dataset_dir / "dataset-metadata.json").is_file():
        raise SystemExit(f"{dataset_dir} missing dataset-metadata.json; refusing to stage")
    # Remove any leftover backup/temp files from dataset dir so they are not uploaded.
    for junk in dataset_dir.glob("*.prev"):
        junk.unlink()
    dst = dataset_dir / "maxxen1.0.0.ranker"
    if dst.is_file():
        bak_dir = ROOT / "stage" / "m5_sprt" / "backups"
        bak_dir.mkdir(parents=True, exist_ok=True)
        bak = bak_dir / f"maxxen1.0.0.ranker.{int(time.time())}.bak"
        shutil.copy2(dst, bak)
        print(f"BACKED_UP_PREVIOUS_DATASET_RANKER {bak} sha256={sha256(bak)}")
    shutil.copy2(src, dst)
    dst_sha = sha256(dst)
    if dst_sha != src_sha:
        raise SystemExit(f"copy hash mismatch: src={src_sha} dst={dst_sha}")
    print(f"STAGED_DATASET_RANKER {dst} bytes={dst.stat().st_size} sha256={dst_sha}")
    print("DATASET_DIR_FILES", sorted(p.name for p in dataset_dir.iterdir()))
    return dst_sha


def push_dataset(dataset_dir: Path, notes: str, wait_timeout: int = 600) -> None:
    api = kaggle_api()
    print(f"PUSHING_DATASET {DATASET_REF} from {dataset_dir}", flush=True)
    resp = api.dataset_create_version(
        str(dataset_dir), version_notes=notes, quiet=False, convert_to_csv=False, dir_mode="skip"
    )
    print("DATASET_PUSH_RESPONSE", getattr(resp, "status", None), getattr(resp, "message", None), getattr(resp, "url", None), flush=True)
    deadline = time.time() + wait_timeout
    last = None
    ready = False
    while time.time() < deadline:
        try:
            st = api.dataset_status(DATASET_REF)
            st_str = getattr(st, "status", str(st))
        except Exception as e:
            st_str = f"poll_err:{e!r}"
        if st_str != last:
            print(f"DATASET_STATUS {st_str}", flush=True)
            last = st_str
        if "ready" in st_str.lower():
            ready = True
            break
        if "error" in st_str.lower():
            raise SystemExit(f"dataset status error: {st_str}")
        time.sleep(8)
    if not ready:
        print("WARNING: dataset status not 'ready' before timeout", flush=True)
    try:
        files = api.dataset_list_files(DATASET_REF)
        flist = getattr(files, "files", None) or files or []
        print("DATASET_FILES", [getattr(f, "name", str(f)) for f in flist], flush=True)
    except Exception as e:
        print("DATASET_FILES_ERR", repr(e), flush=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--local-file", type=Path, help="Local ranker file to hash/validate")
    ap.add_argument("--expected-sha", default=None, help="Expected SHA-256 for local/staged ranker")
    ap.add_argument("--set-expected-sha", default=None, help="Update v4 gpu_sprt.py expected_ranker_sha256")
    ap.add_argument("--stage-dataset-ranker", type=Path, help="Copy promoted ranker into dataset folder as maxxen1.0.0.ranker")
    ap.add_argument("--dataset-dir", type=Path, default=DEFAULT_DATASET_DIR)
    ap.add_argument("--push-dataset", action="store_true", help="Upload new dataset version frmaxxen/maxxen-assets (only when instructed)")
    ap.add_argument("--notes", default="Update maxxen1.0.0.ranker for GPU SPRT v4")
    ap.add_argument("--verify-kernel-spec", action="store_true")
    args = ap.parse_args()

    if args.verify_kernel_spec or args.set_expected_sha is None:
        print("CURRENT_V4_EXPECTED_RANKER_SHA256", get_expected_sha())
    if args.local_file:
        sha = sha256(args.local_file)
        print(f"LOCAL_FILE {args.local_file} bytes={args.local_file.stat().st_size} sha256={sha}")
        if args.expected_sha and sha != args.expected_sha.lower():
            raise SystemExit(f"SHA mismatch: {sha} != {args.expected_sha.lower()}")
    if args.set_expected_sha:
        if args.local_file and sha256(args.local_file) != args.set_expected_sha.lower():
            raise SystemExit("refusing to set expected SHA that does not match --local-file")
        set_expected_sha(args.set_expected_sha)
    if args.stage_dataset_ranker:
        src_sha = sha256(args.stage_dataset_ranker)
        if args.expected_sha and src_sha != args.expected_sha.lower():
            raise SystemExit(f"SHA mismatch vs --expected-sha: {src_sha}")
        dst_sha = stage_ranker(args.stage_dataset_ranker, args.dataset_dir)
        if args.push_dataset:
            push_dataset(args.dataset_dir, args.notes)
    elif args.push_dataset:
        print("NOTE: --push-dataset without --stage-dataset-ranker; uploading existing dataset_dir")
        push_dataset(args.dataset_dir, args.notes)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
