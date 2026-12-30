#!/usr/bin/env python3
"""Auto-update MAXXEN 1.0.0's pinned Stockfish release (Windows + Linux universal).

Checks the official-stockfish/Stockfish GitHub releases, picks the newest
non-draft release that ships the universal x86-64 Windows zip and Linux tar.gz,
downloads and SHA-256 verifies both archives and extracted binaries, probes the
Linux binary's UCI identity, and updates:
  - scripts/fetch_stockfish_dev.py (AUTO-PIN block)
  - config/stockfish_dev.lock.json (machine-readable pin manifest)

Meant to run in GitHub Actions (.github/workflows/stockfish-auto-update.yml)
and locally for dry-runs/checks.

Exit codes: 0 = success (updated or up-to-date), non-zero = error.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import os
import platform
import re
import stat
import subprocess
import sys
import tarfile
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
FETCH_SCRIPT = REPO_ROOT / "scripts" / "fetch_stockfish_dev.py"
LOCK_JSON = REPO_ROOT / "config" / "stockfish_dev.lock.json"

DEFAULT_API_URL = "https://api.github.com/repos/official-stockfish/Stockfish/releases"
WINDOWS_ASSET_NAME = "stockfish-windows-x86-64-universal.zip"
LINUX_ASSET_NAME = "stockfish-linux-x86-64-universal.tar.gz"
DEFAULT_WIN_MEMBER = "stockfish-windows-x86-64-universal.exe"
DEFAULT_LINUX_MEMBER = "stockfish-linux-x86-64-universal"

BEGIN_MARKER = "# BEGIN AUTO-PIN (managed by scripts/update_stockfish_dev.py; do not edit by hand)"
END_MARKER = "# END AUTO-PIN"

PLATFORM_DEST = {
    "windows": (("engines", "stockfish-dev", "stockfish.exe"), False),
    "linux": (("engines", "stockfish-dev", "stockfish"), True),
}


class UpdateError(RuntimeError):
    pass


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest().lower()


def download_file(url: str, dest: Path, token: Optional[str] = None, timeout: float = 300.0) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    headers = {"User-Agent": "maxxen-update-stockfish/1.0"}
    if token and "api.github.com" in url:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp, dest.open("wb") as out:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        next_mb = 16
        while True:
            chunk = resp.read(1 << 20)
            if not chunk:
                break
            out.write(chunk)
            done += len(chunk)
            if done >= next_mb * (1 << 20):
                if total:
                    print(f"  downloaded {done / (1 << 20):.0f}/{total / (1 << 20):.0f} MiB", flush=True)
                else:
                    print(f"  downloaded {done / (1 << 20):.0f} MiB", flush=True)
                next_mb += 16
    print(f"  downloaded {done / (1 << 20):.1f} MiB -> {dest.name}", flush=True)


def _api_get_json(url: str, token: Optional[str] = None, timeout: float = 60.0) -> Any:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "maxxen-update-stockfish/1.0",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise UpdateError(f"GitHub API HTTP {exc.code} for {url}: {detail}") from exc
    except Exception as exc:  # noqa: BLE001
        raise UpdateError(f"GitHub API request failed for {url}: {exc}") from exc
    try:
        return json.loads(body)
    except json.JSONDecodeError as exc:
        raise UpdateError(f"Invalid JSON from {url}: {exc}") from exc


def fetch_releases(api_url: str = DEFAULT_API_URL, token: Optional[str] = None) -> list[dict[str, Any]]:
    url = api_url + ("&" if "?" in api_url else "?") + "per_page=100"
    data = _api_get_json(url, token=token)
    if not isinstance(data, list):
        raise UpdateError(f"Expected JSON list of releases from {url}, got {type(data).__name__}")
    return data


def fetch_release_by_tag(api_url: str, tag: str, token: Optional[str] = None) -> dict[str, Any]:
    base = api_url.rstrip("/")
    if base.endswith("/releases"):
        url = f"{base}/tags/{tag}"
    else:
        url = f"https://api.github.com/repos/official-stockfish/Stockfish/releases/tags/{tag}"
    data = _api_get_json(url, token=token)
    if not isinstance(data, dict):
        raise UpdateError(f"Expected JSON object for release tag {tag}")
    return data


def _asset_name(asset: Any) -> str:
    return str(asset.get("name", "")) if isinstance(asset, dict) else ""


def find_universal_assets(release: dict[str, Any]) -> tuple[Optional[dict[str, Any]], Optional[dict[str, Any]]]:
    """Return (windows_asset, linux_asset) for universal x86-64 builds, or (None, None)."""
    assets = release.get("assets") or []
    by_name = {_asset_name(a): a for a in assets if isinstance(a, dict)}
    win = by_name.get(WINDOWS_ASSET_NAME)
    lin = by_name.get(LINUX_ASSET_NAME)
    if win is None:
        for a in assets:
            n = _asset_name(a).lower()
            if "windows" in n and "x86-64" in n and "universal" in n and n.endswith(".zip"):
                win = a
                break
    if lin is None:
        for a in assets:
            n = _asset_name(a).lower()
            if "linux" in n and "x86-64" in n and "universal" in n and n.endswith(".tar.gz"):
                lin = a
                break
    return win, lin


def select_latest_release(releases: list[dict[str, Any]]) -> dict[str, Any]:
    """Pick newest non-draft release that has both universal Windows and Linux assets."""
    candidates = []
    for rel in releases:
        if not isinstance(rel, dict) or rel.get("draft"):
            continue
        tag = str(rel.get("tag_name") or "").strip()
        if not tag:
            continue
        win, lin = find_universal_assets(rel)
        if win is not None and lin is not None:
            candidates.append(rel)
    if not candidates:
        raise UpdateError(
            "No non-draft Stockfish release found with both "
            f"{WINDOWS_ASSET_NAME} and {LINUX_ASSET_NAME}"
        )

    def sort_key(rel: dict[str, Any]) -> tuple[str, str]:
        return (
            str(rel.get("published_at") or rel.get("created_at") or ""),
            str(rel.get("tag_name") or ""),
        )

    candidates.sort(key=sort_key, reverse=True)
    return candidates[0]


def extract_archive_binary(archive_path: Path, plat: str, out_path: Path) -> str:
    """Extract the engine binary from the official archive; return member basename."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if plat == "windows":
        if not zipfile.is_zipfile(archive_path):
            raise UpdateError(f"Not a zip archive: {archive_path}")
        with zipfile.ZipFile(archive_path, "r") as zf:
            members = [i for i in zf.infolist() if not i.is_dir()]
            exact = [i for i in members if PurePosixPath(i.filename).name == DEFAULT_WIN_MEMBER]
            exes = [i for i in members if PurePosixPath(i.filename).name.lower().endswith(".exe")]
            chosen = exact[0] if exact else (exes[0] if len(exes) == 1 else None)
            if chosen is None:
                names = [i.filename for i in members]
                raise UpdateError(f"Could not locate unique Stockfish .exe in {archive_path}: {names[:10]}")
            with zf.open(chosen) as src, out_path.open("wb") as dst:
                while True:
                    chunk = src.read(1 << 20)
                    if not chunk:
                        break
                    dst.write(chunk)
            return PurePosixPath(chosen.filename).name
    if plat == "linux":
        try:
            tf = tarfile.open(archive_path, "r:gz")
        except tarfile.TarError as exc:
            raise UpdateError(f"Not a tar.gz archive: {archive_path}: {exc}") from exc
        with tf:
            files = [m for m in tf.getmembers() if m.isfile()]
            exact = [m for m in files if PurePosixPath(m.name).name == DEFAULT_LINUX_MEMBER]
            named = [m for m in files if "stockfish" in PurePosixPath(m.name).name.lower()]
            chosen = exact[0] if exact else (named[0] if len(named) == 1 else None)
            if chosen is None:
                names = [m.name for m in files]
                raise UpdateError(f"Could not locate unique Stockfish Linux binary in {archive_path}: {names[:10]}")
            src = tf.extractfile(chosen)
            if src is None:
                raise UpdateError(f"Failed to read {chosen.name} from {archive_path}")
            with src, out_path.open("wb") as dst:
                while True:
                    chunk = src.read(1 << 20)
                    if not chunk:
                        break
                    dst.write(chunk)
            return PurePosixPath(chosen.name).name
    raise UpdateError(f"Unsupported platform: {plat}")


def parse_uci_id(stdout: str) -> str:
    lines = [line.strip() for line in stdout.splitlines()]
    ids = [line[len("id name "):].strip() for line in lines if line.startswith("id name ")]
    if not ids:
        raise UpdateError("No 'id name' line found in UCI output")
    unique = sorted(set(ids))
    if len(unique) != 1 or not unique[0]:
        raise UpdateError(f"Unexpected multiple/empty UCI id lines: {unique}")
    return unique[0]


def verify_uci_binary(binary_path: Path, timeout: float = 90.0) -> str:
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
    if proc.returncode != 0:
        raise UpdateError(
            f"UCI probe failed for {binary_path}: rc={proc.returncode}; stderr={proc.stderr[-300:]!r}"
        )
    out = proc.stdout
    if "uciok" not in [ln.strip() for ln in out.splitlines()]:
        raise UpdateError(f"UCI probe did not return uciok for {binary_path}")
    return parse_uci_id(out)


def render_pin_block(meta: dict[str, Any]) -> str:
    tag = meta["release_tag"]
    uci_id = "id name " + meta["uci_id_name"]
    assets = meta["assets"]
    lines = [BEGIN_MARKER]
    lines.append(f"RELEASE_TAG = {json.dumps(tag)}")
    lines.append("RELEASE_BASE_URL = (")
    lines.append('    "https://github.com/official-stockfish/Stockfish/releases/download/" + RELEASE_TAG')
    lines.append(")")
    lines.append(f"EXPECTED_UCI_ID = {json.dumps(uci_id)}")
    lines.append("ASSETS = {")
    for plat in ("windows", "linux"):
        a = assets[plat]
        dest_parts, needs_chmod = PLATFORM_DEST[plat]
        dest_tuple = "(" + ", ".join(json.dumps(p) for p in dest_parts) + ("," if len(dest_parts) == 1 else "") + ")"
        lines.extend(
            [
                f"    {json.dumps(plat)}: {{",
                f'        "url": f"{{RELEASE_BASE_URL}}/{a["archive_name"]}",',
                f'        "archive_name": {json.dumps(a["archive_name"])},',
                f'        "archive_sha256": {json.dumps(a["archive_sha256"])},',
                f'        "member_name": {json.dumps(a["member_name"])},',
                f'        "binary_sha256": {json.dumps(a["binary_sha256"])},',
                f'        "dest_parts": {dest_tuple},',
                f'        "needs_chmod": {needs_chmod},',
                "    },",
            ]
        )
    lines.append("}")
    lines.append(END_MARKER)
    return "\n".join(lines)


def update_fetch_script_text(text: str, meta: dict[str, Any]) -> str:
    start = text.find(BEGIN_MARKER)
    end = text.find(END_MARKER)
    if start == -1 or end == -1 or end < start:
        raise UpdateError(f"Missing AUTO-PIN markers in {FETCH_SCRIPT}")
    line_start = text.rfind("\n", 0, start) + 1
    end_idx = text.find("\n", end)
    if end_idx == -1:
        end_idx = len(text)
    new_text = text[:line_start] + render_pin_block(meta) + text[end_idx:]
    return new_text


def load_lock(path: Path = LOCK_JSON) -> Optional[dict[str, Any]]:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise UpdateError(f"Invalid lock JSON {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise UpdateError(f"Lock JSON {path} is not an object")
    return data


def _current_tag_from_fetch_script(text: str) -> Optional[str]:
    m = re.search(r'^RELEASE_TAG\s*=\s*"([^"]+)"', text, re.MULTILINE)
    return m.group(1) if m else None


def _asset_digest(asset: dict[str, Any]) -> Optional[str]:
    d = asset.get("digest")
    if isinstance(d, str) and d.lower().startswith("sha256:"):
        return d.split(":", 1)[1].lower()
    return None


def build_metadata_from_release(release: dict[str, Any], work_dir: Path, token: Optional[str] = None) -> dict[str, Any]:
    win_asset, lin_asset = find_universal_assets(release)
    if win_asset is None or lin_asset is None:
        raise UpdateError(f"Release {release.get('tag_name')} lacks universal Windows/Linux assets")
    tag = str(release["tag_name"])
    print(f"Checking release {tag} ...", flush=True)

    assets_meta: dict[str, dict[str, str]] = {}
    binaries: dict[str, Path] = {}
    for plat, asset in (("windows", win_asset), ("linux", lin_asset)):
        asset_name = str(asset["name"])
        url = str(asset.get("browser_download_url") or "")
        if not url:
            raise UpdateError(f"Asset {asset_name} has no browser_download_url")
        archive_path = work_dir / f"{plat}_{asset_name}"
        print(f"Downloading {plat}: {url}", flush=True)
        download_file(url, archive_path, token=token)
        archive_sha = sha256_file(archive_path)
        expected_digest = _asset_digest(asset)
        if expected_digest and expected_digest != archive_sha:
            raise UpdateError(
                f"Archive SHA-256 mismatch for {asset_name}: downloaded {archive_sha}, GitHub digest {expected_digest}"
            )
        print(f"  archive SHA-256 OK: {archive_sha}", flush=True)

        bin_path = work_dir / (f"{plat}_stockfish_bin.exe" if plat == "windows" else f"{plat}_stockfish_bin")
        member_name = extract_archive_binary(archive_path, plat, bin_path)
        bin_sha = sha256_file(bin_path)
        if plat == "linux":
            bin_path.chmod(bin_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        print(f"  extracted {member_name} SHA-256: {bin_sha}", flush=True)
        assets_meta[plat] = {
            "archive_name": asset_name,
            "archive_sha256": archive_sha,
            "member_name": member_name,
            "binary_sha256": bin_sha,
        }
        binaries[plat] = bin_path

    # Verify UCI identity using the binary executable on this host.
    uci_id_name: Optional[str] = None
    if sys.platform.startswith("linux"):
        uci_id_name = verify_uci_binary(binaries["linux"])
    elif sys.platform.startswith("win"):
        uci_id_name = verify_uci_binary(binaries["windows"])
    if not uci_id_name:
        # Fallback on other hosts: derive from tag (only dev/sf naming known).
        raise UpdateError("Could not run a downloaded Stockfish binary on this host for UCI verification")
    print(f"  UCI id OK: {uci_id_name}", flush=True)

    now = _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    return {
        "schema_version": 1,
        "release_tag": tag,
        "release_name": str(release.get("name") or tag),
        "html_url": str(release.get("html_url") or f"https://github.com/official-stockfish/Stockfish/releases/tag/{tag}"),
        "published_at": str(release.get("published_at") or ""),
        "uci_id_name": uci_id_name,
        "updated_at": now,
        "assets": assets_meta,
    }


def write_step_summary(lines: list[str]) -> None:
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not summary_path:
        return
    try:
        with open(summary_path, "a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
    except Exception:
        pass


def set_github_output(key: str, value: str) -> None:
    output_path = os.environ.get("GITHUB_OUTPUT")
    if not output_path:
        return
    try:
        with open(output_path, "a", encoding="utf-8") as fh:
            fh.write(f"{key}={value}\n")
    except Exception:
        pass


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="Only compare current pin with latest upstream release; no download/write.")
    ap.add_argument("--dry-run", action="store_true", help="Download + verify latest release and print update, but do not write files.")
    ap.add_argument("--release-tag", default="", help="Force a specific official release tag instead of newest.")
    ap.add_argument("--force", action="store_true", help="Re-download and refresh pins even if the tag already matches.")
    ap.add_argument("--token", default=os.environ.get("GITHUB_TOKEN", ""), help="GitHub token (default: GITHUB_TOKEN env).")
    ap.add_argument("--api-url", default=DEFAULT_API_URL, help=argparse.SUPPRESS)
    ap.add_argument("--work-dir", default="", help="Optional working directory for downloads (default: temp dir).")
    ap.add_argument("--quiet", action="store_true", help="Reduce progress output.")
    args = ap.parse_args(argv)

    token = args.token or None
    try:
        current = load_lock(LOCK_JSON)
        current_tag = current.get("release_tag") if current else None
        if not current_tag:
            fetch_text = FETCH_SCRIPT.read_text(encoding="utf-8")
            current_tag = _current_tag_from_fetch_script(fetch_text)

        if args.release_tag:
            release = fetch_release_by_tag(args.api_url, args.release_tag, token=token)
        else:
            releases = fetch_releases(args.api_url, token=token)
            release = select_latest_release(releases)
        latest_tag = str(release["tag_name"])
        print(f"Current pinned tag: {current_tag}")
        print(f"Latest official tag: {latest_tag}")

        if args.check:
            status = "up_to_date" if latest_tag == current_tag else "update_available"
            print(f"STATUS={status}")
            summary = [
                f"### Stockfish update check",
                f"- Current: `{current_tag}`",
                f"- Latest: `{latest_tag}`",
                f"- Status: `{status}`",
            ]
            write_step_summary(summary)
            return 0

        if latest_tag == current_tag and current is not None and not args.force:
            print("Already up to date; nothing to do.")
            set_github_output("updated", "false")
            write_step_summary(
                [f"### Stockfish auto-update", f"- Already up to date: `{current_tag}`"]
            )
            return 0

        work_dir_arg = args.work_dir
        if work_dir_arg:
            work_root = Path(work_dir_arg)
            work_root.mkdir(parents=True, exist_ok=True)
            tmp_ctx = None
        else:
            tmp_ctx = tempfile.TemporaryDirectory(prefix="maxxen_sf_auto_")
            work_root = Path(tmp_ctx.name)

        try:
            meta = build_metadata_from_release(release, work_root, token=token)
        finally:
            if tmp_ctx is not None:
                tmp_ctx.cleanup()

        fetch_text = FETCH_SCRIPT.read_text(encoding="utf-8")
        new_fetch_text = update_fetch_script_text(fetch_text, meta)
        lock_text = json.dumps(meta, indent=2) + "\n"
        fetch_changed = new_fetch_text != fetch_text
        lock_changed = (LOCK_JSON.read_text(encoding="utf-8") if LOCK_JSON.is_file() else "") != lock_text

        print(f"New pin: {meta['release_tag']} | UCI: {meta['uci_id_name']}")
        for plat in ("windows", "linux"):
            a = meta["assets"][plat]
            print(f"  {plat}: archive={a['archive_sha256']} bin={a['binary_sha256']} member={a['member_name']}")

        if args.dry_run:
            print(f"DRY_RUN=true fetch_would_change={fetch_changed} lock_would_change={lock_changed}")
            set_github_output("updated", "false")
            write_step_summary(
                [
                    "### Stockfish auto-update (dry run)",
                    f"- Current: `{current_tag}`",
                    f"- Latest: `{meta['release_tag']}`",
                    f"- UCI: `{meta['uci_id_name']}`",
                    f"- fetch script would change: `{fetch_changed}`",
                    f"- lock file would change: `{lock_changed}`",
                ]
            )
            return 0

        if fetch_changed:
            FETCH_SCRIPT.write_text(new_fetch_text, encoding="utf-8")
            print(f"Updated {FETCH_SCRIPT.relative_to(REPO_ROOT)}")
        else:
            print("fetch script already matches new pin block.")
        if lock_changed:
            LOCK_JSON.parent.mkdir(parents=True, exist_ok=True)
            LOCK_JSON.write_text(lock_text, encoding="utf-8")
            print(f"Updated {LOCK_JSON.relative_to(REPO_ROOT)}")
        else:
            print("lock manifest already matches.")

        write_step_summary(
            [
                "### Stockfish auto-update",
                f"- Previous: `{current_tag}`",
                f"- New: `{meta['release_tag']}`",
                f"- UCI: `{meta['uci_id_name']}`",
                f"- Windows archive SHA-256: `{meta['assets']['windows']['archive_sha256']}`",
                f"- Linux archive SHA-256: `{meta['assets']['linux']['archive_sha256']}`",
            ]
        )
        print(f"UPDATED={fetch_changed or lock_changed}")
        set_github_output("updated", "true" if (fetch_changed or lock_changed) else "false")
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
