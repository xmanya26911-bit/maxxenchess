#!/usr/bin/env python3
"""Download and SHA-256 verify all 3-4-5 piece Syzygy tablebase files from Lichess.

Files are downloaded into bench/_syzygy_download, verified against the official
sha256 manifest, and moved into bench/syzygy only after every file passes.
"""
from __future__ import annotations

import concurrent.futures
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HOME = Path(r"D:\MAXXENCHESS")
TMP_DIR = HOME / "bench" / "_syzygy_download"
FINAL_DIR = HOME / "bench" / "syzygy"
BASE = "https://tablebase.lichess.ovh/tables/standard/"


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load_manifest():
    sha_txt = urllib.request.urlopen(BASE + "sha256", timeout=30).read().decode("utf-8")
    sha_map = {}
    for line in sha_txt.splitlines():
        parts = line.split()
        if len(parts) >= 2:
            sha_map[parts[1]] = parts[0]
    bytes_txt = urllib.request.urlopen(BASE + "bytes.tsv", timeout=30).read().decode("utf-8")
    size_map = {}
    for line in bytes_txt.splitlines():
        parts = line.split()
        if len(parts) >= 2:
            size_map[parts[1]] = int(parts[0])
    dl_txt = urllib.request.urlopen(BASE + "download.txt", timeout=30).read().decode("utf-8")
    urls = []
    for u in dl_txt.splitlines():
        u = u.strip()
        if not u:
            continue
        if "/3-4-5-wdl/" in u or "/3-4-5-dtz/" in u:
            name = u.rsplit("/", 1)[-1]
            if name in sha_map:
                urls.append((name, u, sha_map[name], size_map.get(name, 0)))
    return urls


def fetch_one(item):
    name, url, expected_sha, expected_size = item
    dest = TMP_DIR / name
    if dest.is_file() and sha256_file(dest) == expected_sha:
        return True, f"SKIP {name} (already verified)"
    for attempt in range(1, 5):
        dest.unlink(missing_ok=True)
        r = subprocess.run(
            ["curl.exe", "-4", "-L", "--fail", "--retry", "2", "--retry-delay", "2",
             "--connect-timeout", "30", "--max-time", "1800", "-sS", "-o", str(dest), url],
            capture_output=True, text=True,
        )
        if r.returncode == 0 and dest.is_file():
            actual = sha256_file(dest)
            if actual == expected_sha and (expected_size == 0 or dest.stat().st_size == expected_size):
                return True, f"OK {name} ({dest.stat().st_size} B)"
        time.sleep(2)
    return False, f"FAIL {name} after 4 attempts (last rc={r.returncode} err={r.stderr[:200]})"


def main() -> int:
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    items = load_manifest()
    total_bytes = sum(i[3] for i in items)
    print(f"Syzygy 3-4-5 files={len(items)} total={total_bytes/1048576:.1f} MB", flush=True)
    t0 = time.time()
    failures = []
    done = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as ex:
        futs = {ex.submit(fetch_one, it): it for it in items}
        for fut in concurrent.futures.as_completed(futs):
            ok, msg = fut.result()
            done += 1
            if not ok:
                failures.append(msg)
                print(msg, flush=True)
            elif done % 20 == 0 or done == len(items) or "SKIP" not in msg and done <= 10:
                print(f"[{done}/{len(items)}] {msg} elapsed={time.time()-t0:.1f}s", flush=True)
    if failures:
        print(f"FAILED {len(failures)} files", flush=True)
        for f in failures[:10]:
            print(" ", f, flush=True)
        return 1

    FINAL_DIR.mkdir(parents=True, exist_ok=True)
    manifest_files = []
    for name, url, expected_sha, expected_size in items:
        src = TMP_DIR / name
        dst = FINAL_DIR / name
        if dst.exists():
            dst.unlink()
        shutil.move(str(src), str(dst))
        manifest_files.append({"file": name, "bytes": dst.stat().st_size, "sha256": expected_sha})
    manifest = {
        "dataset": "syzygy-3-4-5-piece",
        "source": "https://tablebase.lichess.ovh/tables/standard/",
        "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "file_count": len(manifest_files),
        "total_bytes": sum(f["bytes"] for f in manifest_files),
        "files": manifest_files,
    }
    (FINAL_DIR / "syzygy_345_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"SYZYGY_COMPLETE files={len(manifest_files)} total_bytes={manifest['total_bytes']} elapsed={time.time()-t0:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
