#!/usr/bin/env python3
"""M0 acceptance validator for MAXXEN 1.0.0.

Checks:
1. Portable C++20 toolchain executables work (cmake, ninja, g++).
2. config/baselines.lock is valid JSON and every pinned artifact hash matches.
3. D:\\MAXXENCHESS\\build\\maxxen-1.0.0.exe responds to UCI handshake.
4. Pinned Stockfish 19 binary responds to UCI/isready handshake.
5. Pinned Lc0 smoke binary responds to UCI/isready handshake.
6. H:\\MAXXENCHESS data lake tree exists and manifests verify.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

D_ROOT = Path(r"D:\MAXXENCHESS")
H_ROOT = Path(r"H:\MAXXENCHESS")
LOCK = D_ROOT / "config" / "baselines.lock"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def run_uci(
    exe: Path,
    commands: list[str],
    args: list[str] | None = None,
    timeout: int = 60,
    cwd: Path | None = None,
) -> tuple[int, str, str]:
    cmd = [str(exe)] + (args or [])
    inp = "\n".join(commands) + "\n"
    proc = subprocess.run(
        cmd,
        input=inp,
        text=True,
        capture_output=True,
        timeout=timeout,
        cwd=str(cwd or exe.parent),
    )
    return proc.returncode, proc.stdout, proc.stderr


def check_toolchain() -> list[str]:
    errors: list[str] = []
    tools = {
        "cmake": (D_ROOT / "tools" / "cmake" / "bin" / "cmake.exe", ["--version"]),
        "ninja": (D_ROOT / "tools" / "ninja" / "ninja.exe", ["--version"]),
        "g++": (D_ROOT / "tools" / "mingw64" / "bin" / "g++.exe", ["--version"]),
    }
    for name, (exe, args) in tools.items():
        if not exe.is_file():
            errors.append(f"toolchain missing: {name} at {exe}")
            continue
        r = subprocess.run([str(exe)] + args, capture_output=True, text=True, timeout=30)
        first = (r.stdout or r.stderr).splitlines()[0] if (r.stdout or r.stderr) else ""
        print(f"TOOL {name}: exit={r.returncode} {first}")
        if r.returncode != 0:
            errors.append(f"toolchain failed: {name}")
    return errors


def check_lock() -> tuple[dict | None, list[str]]:
    errors: list[str] = []
    if not LOCK.is_file():
        return None, [f"missing lockfile: {LOCK}"]
    try:
        lock = json.loads(LOCK.read_text(encoding="utf-8"))
    except Exception as exc:
        return None, [f"invalid lockfile JSON: {exc}"]

    artifacts = lock.get("artifacts", [])
    if not artifacts:
        errors.append("lockfile has no artifacts list")
    for art in artifacts:
        p = D_ROOT / art["path"]
        if not p.is_file():
            errors.append(f"missing artifact: {art['path']}")
            continue
        actual = sha256_file(p)
        ok = actual == art["sha256"]
        print(f"LOCK {'OK  ' if ok else 'FAIL'} {art['path']} bytes={p.stat().st_size} sha256={actual}")
        if not ok:
            errors.append(f"sha256 mismatch for {art['path']}: expected {art['sha256']} got {actual}")

    # Extra invariant: SF NNUE filename must encode first 12 hex chars of its SHA-256.
    for art in artifacts:
        if art.get("role") == "stockfish_nnue":
            if not art["sha256"].startswith("1a298aa575a0"):
                errors.append(f"SF NNUE sha256 {art['sha256']} does not match nn-1a298aa575a0.nnue")
    return lock, errors


def check_maxxen_stub() -> list[str]:
    errors: list[str] = []
    stub = D_ROOT / "build" / "maxxen-1.0.0.exe"
    if not stub.is_file():
        return [f"missing built binary: {stub}"]
    rc, out, err = run_uci(stub, ["uci", "isready", "quit"])
    ok = rc == 0 and "uciok" in out and "readyok" in out and "MAXXEN 1.0.0" in out
    print(f"MAXXEN_STUB {'OK' if ok else 'FAIL'} rc={rc} out={out.strip()!r}")
    if not ok:
        errors.append(f"maxxen stub handshake failed rc={rc} err={err!r}")
    return errors


def check_stockfish(lock: dict) -> list[str]:
    errors: list[str] = []
    sf = lock["engines"]["stockfish"]
    exe = D_ROOT / sf["binary_path"]
    rc, out, err = run_uci(exe, ["uci", "isready", "quit"], timeout=60)
    ok = rc == 0 and "uciok" in out and "readyok" in out and "Stockfish" in out
    eval_line = [ln for ln in out.splitlines() if "EvalFile" in ln or "NNUE" in ln]
    print(f"STOCKFISH {'OK' if ok else 'FAIL'} rc={rc} eval_lines={eval_line[:3]}")
    if not ok:
        errors.append(f"stockfish handshake failed rc={rc} stderr={err[:300]!r}")
    if "nn-1a298aa575a0.nnue" not in out and not any("nn-1a298aa575a0" in ln for ln in eval_line):
        # Universal binaries may embed net; report as note rather than hard fail if hash verified.
        print("STOCKFISH NOTE: default EvalFile string not explicitly surfaced in uci output.")
    return errors


def check_lc0(lock: dict) -> list[str]:
    errors: list[str] = []
    lc0 = lock["engines"]["lc0"]
    smoke = lc0.get("local_smoke_binary", {})
    exe = D_ROOT / smoke["path"]
    if not exe.is_file():
        return [f"missing lc0 smoke binary: {exe}"]
    base_args = smoke.get("smoke_args", ["--backend=onnx-cpu"])
    weights_arg = f"--weights={D_ROOT / lc0['smoke_net_path']}"
    args = list(base_args) + [weights_arg]
    rc, out, err = run_uci(exe, ["uci", "isready", "quit"], args=args, timeout=120)
    ok = rc == 0 and "uciok" in out and "readyok" in out
    print(f"LC0 {'OK' if ok else 'FAIL'} rc={rc} lines={len(out.splitlines())} stderr_tail={err[-200:]!r}")
    if not ok:
        errors.append(f"lc0 handshake failed rc={rc} stdout_tail={out[-300:]!r} stderr_tail={err[-300:]!r}")
    return errors


def check_lake() -> list[str]:
    errors: list[str] = []
    required = ["manifests", "schemas", "raw", "labeled", "disagreements", "games", "sprt", "models"]
    for d in required:
        if not (H_ROOT / d).is_dir():
            errors.append(f"missing H: lake dir: {H_ROOT / d}")
    mdir = H_ROOT / "manifests"
    manifests = sorted(mdir.glob("*.json")) if mdir.is_dir() else []
    if not manifests:
        errors.append("no manifests found on H:")
    for m in manifests:
        try:
            data = json.loads(m.read_text(encoding="utf-8"))
        except Exception as exc:
            errors.append(f"manifest invalid JSON {m}: {exc}")
            continue
        for sh in data.get("shards", []):
            fp = H_ROOT / sh["file"]
            if not fp.is_file():
                errors.append(f"manifest shard missing: {fp}")
                continue
            actual = sha256_file(fp)
            if actual != sh["sha256"]:
                errors.append(f"manifest shard hash mismatch: {fp}")
    print(f"LAKE OK dirs={len(required)} manifests_verified={len(manifests)}")
    return errors


def main() -> int:
    errors: list[str] = []
    errors += check_toolchain()
    lock, lock_errors = check_lock()
    errors += lock_errors
    errors += check_maxxen_stub()
    if lock:
        errors += check_stockfish(lock)
        errors += check_lc0(lock)
    errors += check_lake()

    if errors:
        print("\nFAILURES:")
        for e in errors:
            print(" -", e)
        print("VERDICT: FAIL -- " + "; ".join(errors[:5]))
        return 1
    print("\nVERDICT: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
