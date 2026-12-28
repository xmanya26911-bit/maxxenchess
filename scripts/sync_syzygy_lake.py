#!/usr/bin/env python3
"""Sync verified local 3-4-5 Syzygy tablebases to H:\\MAXXENCHESS\\raw\\syzygy with manifest."""
from __future__ import annotations

import hashlib
import json
import shutil
import sys
import time
from pathlib import Path

HOME = Path(r"D:\MAXXENCHESS")
SRC_DIR = HOME / "bench" / "syzygy"
LAKE_ROOT = Path(r"H:\MAXXENCHESS")
DST_DIR = LAKE_ROOT / "raw" / "syzygy"
MANIFEST_DIR = LAKE_ROOT / "manifests"


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    m = json.loads((SRC_DIR / "syzygy_345_manifest.json").read_text(encoding="utf-8"))
    DST_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    shards = []
    for i, entry in enumerate(m["files"], 1):
        name = entry["file"]
        src = SRC_DIR / name
        dst = DST_DIR / name
        if not src.is_file():
            raise SystemExit(f"missing local syzygy file {src}")
        tmp = dst.with_name(dst.name + ".incoming")
        if tmp.exists():
            tmp.unlink()
        shutil.copy2(src, tmp)
        actual = sha256_file(tmp)
        if actual != entry["sha256"]:
            tmp.unlink(missing_ok=True)
            raise SystemExit(f"hash mismatch syncing {name}: {actual} != {entry['sha256']}")
        if dst.exists():
            dst.unlink()
        tmp.rename(dst)
        readback = sha256_file(dst)
        if readback != entry["sha256"]:
            raise SystemExit(f"readback hash mismatch for {name}")
        shards.append({
            "file": f"raw/syzygy/{name}",
            "bytes": dst.stat().st_size,
            "rows": None,
            "sha256": readback,
        })
        if i % 25 == 0 or i == len(m["files"]):
            print(f"[{i}/{len(m['files'])}] synced {name} elapsed={time.time()-t0:.1f}s", flush=True)

    manifest = {
        "dataset_id": "raw-syzygy-345",
        "tier": "raw",
        "schema_version": 1,
        "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "generator_git_commit": None,
        "baseline_lock_hash": sha256_file(HOME / "config" / "baselines.lock") if (HOME / "config" / "baselines.lock").is_file() else None,
        "record_count": m["file_count"],
        "parent_manifest_id": None,
        "shards": shards,
    }
    mpath = MANIFEST_DIR / "raw-syzygy-345.json"
    mpath.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"SYZYGY_LAKE_SYNC_OK files={len(shards)} bytes={sum(s['bytes'] for s in shards)} manifest={mpath}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
