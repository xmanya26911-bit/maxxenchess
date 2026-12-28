#!/usr/bin/env python3
"""Stage checksummed shards from local D: execution env to H: MAXXEN Data Lake and emit manifests.

Writes a complete shard to H:\\MAXXENCHESS\\..., re-hashes the remote copy to verify
FUSE-rclone integrity, and writes a manifest JSON to H:\\MAXXENCHESS\\manifests\\.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path


def sha256_file(path: Path, chunk_size: int = 4 * 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def git_head(repo: Path) -> str | None:
    try:
        out = subprocess.check_output(
            ["git", "-C", str(repo), "rev-parse", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
        return out or None
    except Exception:
        return None


def sync_one(
    src: Path,
    lake_root: Path,
    relative_dst: Path,
    manifest_dir: Path,
    dataset_id: str,
    tier: str,
    schema_version: int,
    record_count: int | None,
    move: bool,
    dry_run: bool,
    repo: Path,
    baseline_lock: Path | None,
    parent_manifest_id: str | None,
) -> int:
    if not src.is_file():
        print(f"ERROR: source file not found: {src}", file=sys.stderr)
        return 2

    src_bytes = src.stat().st_size
    src_hash = sha256_file(src)
    dst = lake_root / relative_dst

    print(f"SRC  {src} ({src_bytes} bytes) sha256={src_hash}")
    print(f"DST  {dst}")

    if dry_run:
        print("DRY-RUN: no files written.")
        return 0

    dst.parent.mkdir(parents=True, exist_ok=True)
    # Copy via temp file in the same destination dir, then rename after verification.
    tmp_dst = dst.with_name(dst.name + ".incoming")
    if tmp_dst.exists():
        tmp_dst.unlink()

    if move:
        shutil.copy2(src, tmp_dst)
    else:
        shutil.copy2(src, tmp_dst)

    dst_hash = sha256_file(tmp_dst)
    if dst_hash != src_hash:
        tmp_dst.unlink(missing_ok=True)
        print(f"ERROR: hash mismatch after copy: local={src_hash} remote={dst_hash}", file=sys.stderr)
        return 3

    if dst.exists():
        dst.unlink()
    tmp_dst.rename(dst)

    # Re-read final destination to verify FUSE flush/read-back.
    final_hash = sha256_file(dst)
    if final_hash != src_hash:
        print(f"ERROR: post-rename readback mismatch: {final_hash} != {src_hash}", file=sys.stderr)
        return 4
    if dst.stat().st_size != src_bytes:
        print("ERROR: post-rename size mismatch", file=sys.stderr)
        return 5

    if move:
        src.unlink()

    manifest_dir.mkdir(parents=True, exist_ok=True)
    baseline_hash = sha256_file(baseline_lock) if baseline_lock and baseline_lock.is_file() else None
    manifest = {
        "dataset_id": dataset_id,
        "tier": tier,
        "schema_version": schema_version,
        "created_utc": utc_now(),
        "generator_git_commit": git_head(repo),
        "baseline_lock_hash": baseline_hash,
        "record_count": record_count,
        "parent_manifest_id": parent_manifest_id,
        "shards": [
            {
                "file": relative_dst.as_posix(),
                "bytes": src_bytes,
                "rows": record_count,
                "sha256": final_hash,
            }
        ],
    }
    mpath = manifest_dir / f"{dataset_id}.json"
    mpath.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"OK   manifest={mpath} sha256={final_hash}")
    return 0


def verify_manifest(manifest_path: Path, lake_root: Path) -> int:
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    failures = 0
    for shard in data.get("shards", []):
        p = lake_root / shard["file"]
        if not p.is_file():
            print(f"FAIL missing {p}")
            failures += 1
            continue
        actual = sha256_file(p)
        size = p.stat().st_size
        ok = actual == shard["sha256"] and size == shard["bytes"]
        print(f"{'OK  ' if ok else 'FAIL'} {p} bytes={size} sha256={actual}")
        if not ok:
            failures += 1
    return 1 if failures else 0


def main() -> int:
    parser = argparse.ArgumentParser(description="MAXXEN D: -> H: manifest staging tool")
    parser.add_argument("--src", type=Path, help="Source file on local execution drive")
    parser.add_argument("--relative-dst", type=Path, help="Destination path relative to lake root, e.g. raw/engines/file.zip")
    parser.add_argument("--lake-root", type=Path, default=Path(r"H:\MAXXENCHESS"))
    parser.add_argument("--manifest-dir", type=Path, default=Path(r"H:\MAXXENCHESS\manifests"))
    parser.add_argument("--dataset-id", help="Manifest dataset id (without .json)")
    parser.add_argument("--tier", default="raw")
    parser.add_argument("--schema-version", type=int, default=1)
    parser.add_argument("--record-count", type=int, default=None)
    parser.add_argument("--move", action="store_true", help="Delete local source after verified remote copy")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--repo", type=Path, default=Path(r"D:\MAXXENCHESS"))
    parser.add_argument("--baseline-lock", type=Path, default=Path(r"D:\MAXXENCHESS\config\baselines.lock"))
    parser.add_argument("--parent-manifest-id", default=None)
    parser.add_argument("--verify-manifest", type=Path, help="Verify an existing manifest against lake root")
    args = parser.parse_args()

    if args.verify_manifest:
        return verify_manifest(args.verify_manifest, args.lake_root)

    if not args.src or not args.relative_dst or not args.dataset_id:
        parser.error("--src, --relative-dst, and --dataset-id are required for sync mode")

    return sync_one(
        src=args.src,
        lake_root=args.lake_root,
        relative_dst=args.relative_dst,
        manifest_dir=args.manifest_dir,
        dataset_id=args.dataset_id,
        tier=args.tier,
        schema_version=args.schema_version,
        record_count=args.record_count,
        move=args.move,
        dry_run=args.dry_run,
        repo=args.repo,
        baseline_lock=args.baseline_lock,
        parent_manifest_id=args.parent_manifest_id,
    )


if __name__ == "__main__":
    raise SystemExit(main())
