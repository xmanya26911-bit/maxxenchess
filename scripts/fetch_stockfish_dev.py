#!/usr/bin/env python3
"""Fetch and verify the pinned official Stockfish release for MAXXEN SF-only play.

Downloads the official universal release asset for the host platform, verifies
the archive SHA-256, extracts the engine binary, verifies its SHA-256, installs
it under engines/stockfish-dev/, and checks the UCI identity line. Keeps the
pinned Stockfish 19 binary under engines/stockfish-19/ untouched.

The pin block below is updated automatically by
scripts/update_stockfish_dev.py (GitHub Actions: .github/workflows/stockfish-auto-update.yml).
"""
from __future__ import annotations

import argparse
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath
from typing import Optional

# BEGIN AUTO-PIN (managed by scripts/update_stockfish_dev.py; do not edit by hand)
RELEASE_TAG = "stockfish-dev-20270101-f520c97e"
RELEASE_BASE_URL = (
    "https://github.com/official-stockfish/Stockfish/releases/download/" + RELEASE_TAG
)
EXPECTED_UCI_ID = "id name Stockfish dev-20270101-f520c97e"
ASSETS = {
    "windows": {
        "url": f"{RELEASE_BASE_URL}/stockfish-windows-x86-64-universal.zip",
        "archive_name": "stockfish-windows-x86-64-universal.zip",
        "archive_sha256": "02da9aa7d4f2230e770972489de1b752de588ec4ee70d028ebb424e56d9887f6",
        "member_name": "stockfish-windows-x86-64-universal.exe",
        "binary_sha256": "f45c1a3113be0366f2842e9e022300d627a69bfa0a4c19b758c125d8f35d7052",
        "dest_parts": ("engines", "stockfish-dev", "stockfish.exe"),
        "needs_chmod": False,
    },
    "linux": {
        "url": f"{RELEASE_BASE_URL}/stockfish-linux-x86-64-universal.tar.gz",
        "archive_name": "stockfish-linux-x86-64-universal.tar.gz",
        "archive_sha256": "0430dc94f28b99434e177c3539f7e0c763af6421b8646a69fe8ae7e2c3516318",
        "member_name": "stockfish-linux-x86-64-universal",
        "binary_sha256": "91b8aba434c8492fc78cd0b4be285f326e2ebef13143eb28b7d3006dfc5317fd",
        "dest_parts": ("engines", "stockfish-dev", "stockfish"),
        "needs_chmod": True,
    },
}
# END AUTO-PIN
REPO_ROOT = Path(__file__).resolve().parent.parent


def detect_platform() -> str:
    if sys.platform.startswith("win"):
        return "windows"
    if sys.platform.startswith("linux"):
        return "linux"
    raise RuntimeError(
        f"Unsupported platform {sys.platform!r}; official universal assets are provided "
        "for windows and linux x86-64 (use --platform to select explicitly)."
    )


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest().lower()


def download_file(url: str, dest: Path, timeout: float = 180.0) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "maxxen-fetch-stockfish-dev/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp, dest.open("wb") as out:
        total = int(resp.headers.get("Content-Length") or 0)
        got = 0
        next_report = 16 << 20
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
                next_report += 16 << 20
        print(f"  downloaded {got / (1 << 20):.1f} MiB total", flush=True)


def extract_binary(archive_path: Path, plat: str, out_path: Path) -> None:
    asset = ASSETS[plat]
    member_name = asset["member_name"]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if plat == "windows":
        with zipfile.ZipFile(archive_path, "r") as zf:
            matches = [
                info
                for info in zf.infolist()
                if not info.is_dir() and PurePosixPath(info.filename).name == member_name
            ]
            if len(matches) != 1:
                raise RuntimeError(
                    f"Expected exactly 1 member named {member_name!r} in {archive_path}, "
                    f"found {len(matches)}"
                )
            with zf.open(matches[0]) as src, out_path.open("wb") as dst:
                shutil.copyfileobj(src, dst, 1 << 20)
    elif plat == "linux":
        with tarfile.open(archive_path, "r:gz") as tf:
            matches = [
                m
                for m in tf.getmembers()
                if m.isfile() and PurePosixPath(m.name).name == member_name
            ]
            if len(matches) != 1:
                raise RuntimeError(
                    f"Expected exactly 1 member named {member_name!r} in {archive_path}, "
                    f"found {len(matches)}"
                )
            src = tf.extractfile(matches[0])
            if src is None:
                raise RuntimeError(f"Could not extract {member_name!r} from {archive_path}")
            with src, out_path.open("wb") as dst:
                shutil.copyfileobj(src, dst, 1 << 20)
    else:
        raise RuntimeError(f"Unsupported platform: {plat}")


def verify_uci(binary_path: Path, timeout: float = 60.0) -> None:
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


def _guard_not_sf19(dest: Path) -> None:
    sf19_dir = (REPO_ROOT / "engines" / "stockfish-19").resolve()
    try:
        dest.resolve().relative_to(sf19_dir)
    except ValueError:
        return
    raise RuntimeError(f"Refusing to modify pinned Stockfish 19 path: {dest}")


def _verify_archive_sha(archive_path: Path, expected_sha256: str) -> str:
    if not archive_path.is_file():
        raise RuntimeError(f"Archive not found: {archive_path}")
    actual = sha256_file(archive_path)
    if actual != expected_sha256.lower():
        raise RuntimeError(
            f"Archive SHA-256 mismatch for {archive_path}: "
            f"expected {expected_sha256.lower()}, got {actual}"
        )
    return actual


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Download, SHA-256 verify, extract and install official Stockfish "
            f"{RELEASE_TAG} into engines/stockfish-dev/ (keeps SF19 untouched)."
        )
    )
    parser.add_argument(
        "--platform",
        choices=["auto", "windows", "linux"],
        default="auto",
        help="Target platform asset (default: auto-detect host OS).",
    )
    parser.add_argument(
        "--archive",
        default="",
        help="Optional local release archive to verify/extract instead of downloading.",
    )
    parser.add_argument(
        "--dest",
        default="",
        help="Destination binary path (default: engines/stockfish-dev/<binary>).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Reinstall even if the destination binary already matches.",
    )
    args = parser.parse_args(argv)

    try:
        plat = detect_platform() if args.platform == "auto" else args.platform
        asset = ASSETS[plat]
        dest = Path(args.dest) if args.dest else REPO_ROOT.joinpath(*asset["dest_parts"])
        _guard_not_sf19(dest)
        arch = platform.machine() or "unknown"
        print(f"Platform: {plat} ({arch})")
        print(f"Release:  {RELEASE_TAG}")
        print(f"UCI id:   {EXPECTED_UCI_ID}")

        if dest.exists() and not args.force:
            actual = sha256_file(dest)
            if actual == asset["binary_sha256"]:
                verify_uci(dest)
                print(f"Already installed: {dest}")
                print(f"Binary SHA-256: {actual} OK")
                print(f"UCI check OK: {EXPECTED_UCI_ID}")
                return 0
            print(
                f"Existing {dest} SHA-256 mismatch ({actual}); reinstalling.",
                flush=True,
            )

        with tempfile.TemporaryDirectory(prefix="maxxen_sfdev_") as tmpdir:
            if args.archive:
                archive_path = Path(args.archive)
                print(f"Using local archive: {archive_path}")
            else:
                archive_path = Path(tmpdir) / asset["archive_name"]
                print(f"Downloading: {asset['url']}", flush=True)
                download_file(asset["url"], archive_path)

            archive_sha = _verify_archive_sha(archive_path, asset["archive_sha256"])
            print(f"Archive SHA-256: {archive_sha} OK", flush=True)

            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp_bin = dest.parent / (dest.name + ".tmp")
            try:
                extract_binary(archive_path, plat, tmp_bin)
                bin_sha = _verify_archive_sha(tmp_bin, asset["binary_sha256"])
                print(f"Extracted {asset['member_name']}: SHA-256 {bin_sha} OK", flush=True)
                if asset["needs_chmod"]:
                    os.chmod(tmp_bin, 0o755)
                os.replace(tmp_bin, dest)
            finally:
                if tmp_bin.exists():
                    tmp_bin.unlink()

        verify_uci(dest)
        print(f"Installed: {dest}")
        print(f"UCI check OK: {EXPECTED_UCI_ID}")
        print("Stockfish 19 under engines/stockfish-19/ was not modified.")
        exe_name = "maxxen-1.0.0.exe" if plat == "windows" else "maxxen-1.0.0"
        print(f"Run MAXXEN SF-only with: build/{exe_name} --config config/maxxen_sf_dev.toml")
        return 0
    except Exception as exc:  # noqa: BLE001 - CLI boundary reports any failure clearly
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
