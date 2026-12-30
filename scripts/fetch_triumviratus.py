#!/usr/bin/env python3
"""Fetch and verify official Triumviratus 9.0 for MAXXEN Triumvirate play.

Downloads the pinned official v9.0 release asset for the host platform (Windows
universal executable, or the Linux CPU variant matching /proc/cpuinfo flags),
verifies its SHA-256, installs it under engines/triumviratus/, and checks the
UCI identity line (`id name Triumviratus - 9.0`). Existing Stockfish binaries
are never modified.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path
from typing import Optional

RELEASE_TAG = "v9.0"
RELEASE_BASE_URL = "https://github.com/Tors3/Triumviratus/releases/download/" + RELEASE_TAG
EXPECTED_UCI_ID = "id name Triumviratus - 9.0"
REPO_ROOT = Path(__file__).resolve().parent.parent

# Official embedded network (documented for provenance; binaries are self-contained).
EMBEDDED_NET_NAME = "nn-lex-hortensia.nnue"
EMBEDDED_NET_BYTES = 205649601
EMBEDDED_NET_SHA256 = "5a33b3786b608819434cd8fc500054e94effa78509eb69ba0a9c089740a9590c"

ASSETS = {
    "windows": {
        "url": f"{RELEASE_BASE_URL}/Triumviratus_9.0_windows_universal.exe",
        "asset_name": "Triumviratus_9.0_windows_universal.exe",
        "sha256": "00c46e5d333acbafbe5bddfbfaa4cb2fe813f08c90b1f9ad5df25f4fd9669013",
        "bytes": 208986624,
        "dest_parts": ("engines", "triumviratus", "Triumviratus_9.0_windows_universal.exe"),
        "needs_chmod": False,
    },
    "linux_avx512": {
        "url": f"{RELEASE_BASE_URL}/Triumviratus_9.0_linux_avx512",
        "asset_name": "Triumviratus_9.0_linux_avx512",
        "sha256": "a0266b06ef35860182f0261e7f763afe592f834c80eacedb54e8849482d94f42",
        "bytes": None,
        "dest_parts": ("engines", "triumviratus", "Triumviratus_9.0_linux_avx512"),
        "needs_chmod": True,
    },
    "linux_avx2": {
        "url": f"{RELEASE_BASE_URL}/Triumviratus_9.0_linux_avx2",
        "asset_name": "Triumviratus_9.0_linux_avx2",
        "sha256": "5eabe7a54494c22eb14462513a41991279220283dea693851621f753cb435e4b",
        "bytes": 208876352,
        "dest_parts": ("engines", "triumviratus", "Triumviratus_9.0_linux_avx2"),
        "needs_chmod": True,
    },
    "linux_avx2-nopext": {
        "url": f"{RELEASE_BASE_URL}/Triumviratus_9.0_linux_avx2-nopext",
        "asset_name": "Triumviratus_9.0_linux_avx2-nopext",
        "sha256": "8619b163fd809bf003dc27dc0c4d980cc51ae8ca4f1e799dc642b18c7b3eb053",
        "bytes": None,
        "dest_parts": ("engines", "triumviratus", "Triumviratus_9.0_linux_avx2-nopext"),
        "needs_chmod": True,
    },
    "linux_sse41": {
        "url": f"{RELEASE_BASE_URL}/Triumviratus_9.0_linux_sse41",
        "asset_name": "Triumviratus_9.0_linux_sse41",
        "sha256": "f0d1271411cf77a0900c2fbcc6cc5bda70ccbb73a02e5cf634f063a72e7690ff",
        "bytes": None,
        "dest_parts": ("engines", "triumviratus", "Triumviratus_9.0_linux_sse41"),
        "needs_chmod": True,
    },
}

LINUX_VARIANTS = ["avx512", "avx2", "avx2-nopext", "sse41"]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest().lower()


def read_cpu_flags() -> set[str]:
    try:
        text = Path("/proc/cpuinfo").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return set()
    for line in text.splitlines():
        if line.lower().startswith("flags"):
            _, _, rest = line.partition(":")
            return {tok.strip().lower() for tok in rest.split() if tok.strip()}
    return set()


def detect_linux_variant(flags: Optional[set[str]] = None) -> str:
    flags = read_cpu_flags() if flags is None else flags
    if {"avx512f", "avx512bw", "avx512vl", "avx512dq"}.issubset(flags):
        return "avx512"
    if "avx2" in flags and "bmi2" in flags:
        return "avx2"
    if "avx2" in flags:
        return "avx2-nopext"
    return "sse41"


def select_key(plat: str, variant: str) -> str:
    if plat == "windows":
        return "windows"
    if plat == "linux":
        v = detect_linux_variant() if variant == "auto" else variant
        if v not in LINUX_VARIANTS:
            raise RuntimeError(f"Unsupported Linux variant {v!r}; choose from {LINUX_VARIANTS}")
        return f"linux_{v}"
    raise RuntimeError(f"Unsupported platform {plat!r}")


def download_file(url: str, dest: Path, timeout: float = 300.0) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "maxxen-fetch-triumviratus/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp, dest.open("wb") as out:
        total = int(resp.headers.get("Content-Length") or 0)
        got = 0
        next_report = 32 << 20
        while True:
            chunk = resp.read(1 << 20)
            if not chunk:
                break
            out.write(chunk)
            got += len(chunk)
            if got >= next_report:
                if total:
                    print(f"  downloaded {got / (1 << 20):.1f} / {total / (1 << 20):.1f} MiB", flush=True)
                else:
                    print(f"  downloaded {got / (1 << 20):.1f} MiB", flush=True)
                next_report += 32 << 20
        print(f"  downloaded {got / (1 << 20):.1f} MiB total", flush=True)


def verify_sha(path: Path, expected: str) -> str:
    if not path.is_file():
        raise RuntimeError(f"File not found: {path}")
    actual = sha256_file(path)
    if actual != expected.lower():
        raise RuntimeError(f"SHA-256 mismatch for {path}: expected {expected.lower()}, got {actual}")
    return actual


def verify_uci(binary_path: Path, timeout: float = 90.0) -> None:
    proc = subprocess.run(
        [str(binary_path)],
        input="uci\nisready\nquit\n",
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )
    lines = [line.strip() for line in proc.stdout.splitlines()]
    if proc.returncode != 0:
        raise RuntimeError(
            f"UCI check failed for {binary_path}: exit code {proc.returncode}; "
            f"stderr={proc.stderr[-300:]!r}"
        )
    if EXPECTED_UCI_ID not in lines or "uciok" not in lines:
        id_lines = [line for line in lines if line.startswith("id name ")]
        raise RuntimeError(
            f"UCI check failed for {binary_path}: expected {EXPECTED_UCI_ID!r} and 'uciok'; "
            f"got id lines {id_lines!r}"
        )


def _guard_not_other_engines(dest: Path) -> None:
    for protected in ("stockfish-19", "stockfish-dev"):
        proto_dir = (REPO_ROOT / "engines" / protected).resolve()
        try:
            dest.resolve().relative_to(proto_dir)
        except ValueError:
            continue
        raise RuntimeError(f"Refusing to modify protected engine path: {dest}")


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Download, SHA-256 verify and install official Triumviratus 9.0 "
            "into engines/triumviratus/ (keeps Stockfish installs untouched)."
        )
    )
    parser.add_argument(
        "--platform",
        choices=["auto", "windows", "linux"],
        default="auto",
        help="Target platform asset (default: auto-detect host OS).",
    )
    parser.add_argument(
        "--variant",
        choices=["auto"] + LINUX_VARIANTS,
        default="auto",
        help="Linux CPU variant (default: auto-detect from /proc/cpuinfo flags).",
    )
    parser.add_argument(
        "--asset",
        default="",
        help="Optional local release executable to verify/install instead of downloading.",
    )
    parser.add_argument(
        "--dest",
        default="",
        help="Destination executable path (default: engines/triumviratus/<asset>).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Reinstall even if the destination binary already matches.",
    )
    args = parser.parse_args(argv)

    try:
        plat = (
            "windows" if sys.platform.startswith("win")
            else "linux" if sys.platform.startswith("linux")
            else sys.platform
        ) if args.platform == "auto" else args.platform
        key = select_key(plat, args.variant)
        asset = ASSETS[key]
        dest = Path(args.dest) if args.dest else REPO_ROOT.joinpath(*asset["dest_parts"])
        _guard_not_other_engines(dest)
        arch = platform.machine() or "unknown"
        print(f"Platform: {plat} ({arch}); asset key: {key}")
        print(f"Release:  Triumviratus {RELEASE_TAG}")
        print(f"UCI id:   {EXPECTED_UCI_ID}")
        print(
            f"Embedded net: {EMBEDDED_NET_NAME} ({EMBEDDED_NET_BYTES} B, "
            f"SHA-256 {EMBEDDED_NET_SHA256})"
        )

        if dest.exists() and not args.force:
            actual = sha256_file(dest)
            if actual == asset["sha256"]:
                verify_uci(dest)
                print(f"Already installed: {dest}")
                print(f"Binary SHA-256: {actual} OK")
                print(f"UCI check OK: {EXPECTED_UCI_ID}")
                return 0
            print(f"Existing {dest} SHA-256 mismatch ({actual}); reinstalling.", flush=True)

        with tempfile.TemporaryDirectory(prefix="maxxen_tri_") as tmpdir:
            if args.asset:
                src_bin = Path(args.asset)
                print(f"Using local asset: {src_bin}")
            else:
                src_bin = Path(tmpdir) / asset["asset_name"]
                print(f"Downloading: {asset['url']}", flush=True)
                download_file(asset["url"], src_bin)

            sha = verify_sha(src_bin, asset["sha256"])
            print(f"Asset SHA-256: {sha} OK", flush=True)

            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp_bin = dest.parent / (dest.name + ".tmp")
            try:
                shutil.copyfile(src_bin, tmp_bin)
                install_sha = verify_sha(tmp_bin, asset["sha256"])
                if asset["needs_chmod"]:
                    os.chmod(tmp_bin, 0o755)
                os.replace(tmp_bin, dest)
            finally:
                if tmp_bin.exists():
                    tmp_bin.unlink()

        verify_uci(dest)
        print(f"Installed: {dest}")
        print(f"UCI check OK: {EXPECTED_UCI_ID}")
        print("Stockfish installs under engines/stockfish-* were not modified.")
        print("Run MAXXEN Triumvirate with: build/maxxen-1.0.0.exe --config config/maxxen_triumvirate.toml")
        return 0
    except Exception as exc:  # noqa: BLE001 - CLI boundary reports any failure clearly
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
