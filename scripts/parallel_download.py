#!/usr/bin/env python3
"""Parallel HTTP Range downloader for MAXXEN large assets (uses curl.exe).

Supports resuming an existing partial file by downloading only the remaining byte
range in parallel chunks, then appending in order and verifying exact byte size.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import math
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def head_content_length(url: str) -> int | None:
    r = subprocess.run(
        ["curl.exe", "-4", "-sIL", "--max-time", "30", url],
        capture_output=True,
        text=True,
    )
    if r.returncode != 0:
        return None
    sizes = [int(m.group(1)) for m in re.finditer(r"(?im)^Content-Length:\s*(\d+)\s*$", r.stdout)]
    sizes = [s for s in sizes if s > 0]
    return sizes[-1] if sizes else None


def fetch_chunk(url: str, start: int, end: int, part_path: Path, retries: int = 4) -> tuple[bool, str]:
    expected = end - start + 1
    last_err = ""
    for attempt in range(1, retries + 1):
        cmd = [
            "curl.exe",
            "-4",
            "-L",
            "--fail",
            "--connect-timeout",
            "30",
            "--max-time",
            "2400",
            "-sS",
            "-r",
            f"{start}-{end}",
            "-o",
            str(part_path),
            url,
        ]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode == 0 and part_path.is_file() and part_path.stat().st_size == expected:
            return True, ""
        size = part_path.stat().st_size if part_path.is_file() else -1
        last_err = f"chunk [{start}-{end}] attempt {attempt}/{retries} rc={r.returncode} size={size}/{expected} err={r.stderr[:200]}"
        time.sleep(2)
    return False, last_err


def main() -> int:
    ap = argparse.ArgumentParser(description="Parallel range downloader (curl.exe)")
    ap.add_argument("--url", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--connections", type=int, default=8)
    ap.add_argument("--chunk-mb", type=int, default=0, help="Chunk size in MB (0 = auto split evenly)")
    ap.add_argument("--resume", action="store_true", help="Resume an existing partial file by appending remaining ranges")
    ap.add_argument("--expected-size", type=int, default=0)
    args = ap.parse_args()

    total = args.expected_size or head_content_length(args.url)
    if not total:
        print("ERROR: could not determine Content-Length; pass --expected-size", file=sys.stderr)
        return 2

    out: Path = args.out
    out.parent.mkdir(parents=True, exist_ok=True)

    start_offset = 0
    if args.resume and out.is_file():
        start_offset = out.stat().st_size
        if start_offset > total:
            print(f"ERROR: existing file {out} is larger ({start_offset}) than expected ({total})", file=sys.stderr)
            return 3
        if start_offset == total:
            print(f"ALREADY COMPLETE {out} ({total} bytes)")
            return 0
        print(f"RESUME {out} at byte {start_offset}/{total} ({100*start_offset/total:.1f}%)")
    else:
        if out.exists():
            out.unlink()

    remaining = total - start_offset
    if args.chunk_mb > 0:
        chunk_size = args.chunk_mb * 1024 * 1024
    else:
        chunk_size = max(4 * 1024 * 1024, math.ceil(remaining / max(1, args.connections)))

    chunks: list[tuple[int, int, Path]] = []
    tmp_dir = Path(tempfile.mkdtemp(prefix="maxxen_dl_"))
    pos = start_offset
    idx = 0
    while pos < total:
        end = min(total - 1, pos + chunk_size - 1)
        chunks.append((pos, end, tmp_dir / f"part_{idx:04d}.bin"))
        pos = end + 1
        idx += 1

    print(f"Downloading {remaining} bytes in {len(chunks)} chunks with {args.connections} connections...")
    t0 = time.time()
    failures: list[str] = []
    done_bytes = 0
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.connections) as ex:
            futs = {ex.submit(fetch_chunk, args.url, s, e, p): (s, e, p) for s, e, p in chunks}
            for fut in concurrent.futures.as_completed(futs):
                s, e, p = futs[fut]
                ok, err = fut.result()
                if not ok:
                    failures.append(err)
                    print(f"FAIL {err}", file=sys.stderr)
                else:
                    done_bytes += e - s + 1
                    print(f"  chunk {s}-{e} OK ({done_bytes}/{remaining})")
        if failures:
            return 4

        mode = "ab" if start_offset > 0 else "wb"
        with out.open(mode) as fout:
            for _, _, p in sorted(chunks, key=lambda c: c[0]):
                with p.open("rb") as fin:
                    shutil.copyfileobj(fin, fout, 4 * 1024 * 1024)
        final_size = out.stat().st_size
        print(f"DONE {out} size={final_size} expected={total} elapsed={time.time()-t0:.1f}s")
        if final_size != total:
            print("ERROR: final size mismatch", file=sys.stderr)
            return 5
        return 0
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
