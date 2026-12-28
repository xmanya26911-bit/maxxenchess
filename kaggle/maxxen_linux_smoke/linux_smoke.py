"""Kaggle CPU/Linux smoke: build MAXXEN from GitHub, SF19 Linux, CuteChess AppImage, run 2-game match."""
from __future__ import annotations

import glob
import hashlib
import json
import os
import platform
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

REPO_URL = "https://github.com/xmanya26911-bit/maxxenchess.git"
MAXXEN_REF = os.environ.get("MAXXEN_REF", "main")
SF_URL = "https://github.com/official-stockfish/Stockfish/releases/download/sf_19/stockfish-linux-x86-64-universal.tar.gz"
SF_SHA256 = "9defc0d4e55d49c65a6d042f3e571a39fcea499ade6dbe741b53b8c65e03611f"
NNUE_URL = "https://media.githubusercontent.com/media/official-stockfish/networks/master/nn-1a298aa575a0.nnue"
NNUE_SHA256 = "1a298aa575a085434d29027978dc36867fe9c5bcea9376654b7a8eba1e52dfc2"
CC_URL = "https://github.com/cutechess/cutechess/releases/download/v1.5.1/Cute_Chess-1.5.1-x86_64.AppImage"
ASSETS_DIR = Path("/kaggle/input/maxxen-assets")
OUT_DIR = Path("/kaggle/working")
WORK = Path("/tmp/maxxen_smoke")


def run(cmd, timeout=1200, env=None, check=False, cwd=None, shell=False):
    t0 = time.time()
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env, cwd=cwd, shell=shell)
    dt = time.time() - t0
    if check and r.returncode != 0:
        raise RuntimeError(f"cmd failed rc={r.returncode} ({dt:.1f}s): {cmd}\nSTDOUT:\n{r.stdout[-2000:]}\nSTDERR:\n{r.stderr[-2000:]}")
    return r, round(dt, 2)


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def download(url: str, dest: Path, timeout=1800):
    dest.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(
        ["curl", "-L", "--fail", "--retry", "4", "--retry-delay", "3",
         "--connect-timeout", "30", "--max-time", str(timeout), "-sS", "-o", str(dest), url],
        capture_output=True, text=True,
    )
    if r.returncode != 0:
        raise RuntimeError(f"download failed {url}: rc={r.returncode} {r.stderr[:500]}")


def find_cutechess_cli(root: Path) -> Path | None:
    for pattern in ["**/cutechess-cli", "**/bin/cutechess-cli"]:
        for p in root.glob(pattern):
            if p.is_file():
                return p
    return None


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)
    res: dict = {"started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "platform": platform.platform()}

    # 1. tool check/install
    missing = [t for t in ("git", "cmake", "ninja", "g++", "curl") if not shutil.which(t)]
    if missing:
        run(["apt-get", "update", "-qq"], timeout=600)
        run(["apt-get", "install", "-y", "-qq", "git", "cmake", "ninja-build", "g++", "curl", "ca-certificates"], timeout=900, check=True)
    ver, _ = run(["bash", "-lc", "g++ --version | head -1; cmake --version | head -1; ninja --version"], timeout=60)
    res["tool_versions"] = ver.stdout.strip().splitlines()

    # 2. clone & build maxxen
    repo = WORK / "maxxenchess"
    if repo.exists():
        shutil.rmtree(repo)
    run(["git", "clone", "--depth", "1", "--branch", MAXXEN_REF, REPO_URL, str(repo)], timeout=600, check=True)
    rev, _ = run(["git", "-C", str(repo), "rev-parse", "HEAD"], timeout=30, check=True)
    res["repo_commit"] = rev.stdout.strip()

    # copy assets from Kaggle dataset (search mounted /kaggle/input recursively)
    (repo / "models").mkdir(parents=True, exist_ok=True)
    (repo / "bench" / "books").mkdir(parents=True, exist_ok=True)
    input_root = Path("/kaggle/input")
    mounted = sorted(str(p) for p in input_root.rglob("*")) if input_root.is_dir() else []
    res["kaggle_input_files"] = mounted[:60]
    print("KAGGLE_INPUT_FILES", res["kaggle_input_files"], flush=True)
    for fname in ("maxxen1.0.0.ranker", "uho_200.epd"):
        matches = list(input_root.rglob(fname)) if input_root.is_dir() else []
        src = matches[0] if matches else (ASSETS_DIR / fname)
        if not src.is_file():
            raise RuntimeError(f"missing asset {fname}; mounted={mounted[:30]}")
        dst = (repo / "models" / fname) if fname.endswith(".ranker") else (repo / "bench" / "books" / fname)
        shutil.copy2(src, dst)
    res["ranker_sha256"] = sha256(repo / "models" / "maxxen1.0.0.ranker")

    r, dt = run(["cmake", "-S", str(repo), "-B", str(repo / "build"), "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release"], timeout=300, check=True)
    res["cmake_sec"] = dt
    r, dt = run(["cmake", "--build", str(repo / "build")], timeout=900, check=True)
    res["build_sec"] = dt
    maxxen_bin = repo / "build" / "maxxen-1.0.0"
    if not maxxen_bin.is_file():
        raise RuntimeError("maxxen binary missing")
    bin_p = subprocess.Popen([str(maxxen_bin), "--config", str(repo / "config" / "maxxen.toml")],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    bin_p.stdin.write("uci\nquit\n")
    bin_p.stdin.flush()
    out, err = bin_p.communicate(timeout=15)
    res["maxxen_uciok"] = "uciok" in out
    print("MAXXEN_UCI", res["maxxen_uciok"], "ERR", err[-500:], flush=True)

    # 3. Stockfish Linux
    sf_tar = WORK / "sf19_linux.tar.gz"
    download(SF_URL, sf_tar, timeout=900)
    sf_sha = sha256(sf_tar)
    res["sf_tar_sha256"] = sf_sha
    if sf_sha != SF_SHA256:
        raise RuntimeError(f"SF sha mismatch {sf_sha}")
    sf_dir = WORK / "sf19"
    if sf_dir.exists():
        shutil.rmtree(sf_dir)
    sf_dir.mkdir(parents=True)
    run(["tar", "-xzf", str(sf_tar), "-C", str(sf_dir)], timeout=300, check=True)
    sf_cands = list(sf_dir.glob("stockfish/stockfish-linux-x86-64-universal"))
    if not sf_cands:
        raise RuntimeError("SF binary not found")
    sf_bin = repo / "engines" / "stockfish-19" / "stockfish"
    sf_bin.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(sf_cands[0], sf_bin)
    sf_bin.chmod(sf_bin.stat().st_mode | stat.S_IEXEC)
    nnue_path = sf_bin.parent / "nn-1a298aa575a0.nnue"
    download(NNUE_URL, nnue_path, timeout=900)
    nnue_sha = sha256(nnue_path)
    res["nnue_sha256"] = nnue_sha
    if nnue_sha != NNUE_SHA256:
        raise RuntimeError(f"NNUE sha mismatch {nnue_sha}")
    p = subprocess.Popen([str(sf_bin)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         text=True, cwd=str(sf_bin.parent))
    p.stdin.write("uci\nisready\ngo depth 8\nquit\n")
    p.stdin.flush()
    out, err = p.communicate(timeout=30)
    res["sf_uciok"] = "uciok" in out and "bestmove " in out
    res["sf_depth8_bestmove"] = [l for l in out.splitlines() if l.startswith("bestmove")]
    print("SF_UCIOK", res["sf_uciok"], res["sf_depth8_bestmove"], "ERR", err[-300:], flush=True)

    # 4. CuteChess AppImage
    cc_img = WORK / "cutechess.AppImage"
    download(CC_URL, cc_img, timeout=900)
    cc_img.chmod(cc_img.stat().st_mode | stat.S_IEXEC)
    cc_extract = WORK / "cc_extract"
    if cc_extract.exists():
        shutil.rmtree(cc_extract)
    cc_extract.mkdir(parents=True)
    r, _ = run([str(cc_img), "--appimage-extract"], timeout=300, cwd=str(cc_extract))
    res["appimage_extract_rc"] = r.returncode
    cli = find_cutechess_cli(cc_extract)
    res["cutechess_cli_path"] = str(cli) if cli else None
    if not cli:
        files = [str(x) for x in cc_extract.rglob("*") if x.is_file()][:80]
        res["extract_files"] = files
        raise RuntimeError(f"cutechess-cli not found in AppImage; files={files[:20]}")
    lib_dirs = [p for p in [cc_extract / "squashfs-root" / "usr" / "lib", cc_extract / "squashfs-root" / "lib"] if p.is_dir()]
    # Build a clean shared-library directory containing Qt/AppImage libs but NOT bundled libc/libstdc++/libgcc,
    # so child engine processes inherit a compatible system runtime.
    clean_libs = WORK / "cc_clean_libs"
    if clean_libs.exists():
        shutil.rmtree(clean_libs)
    clean_libs.mkdir(parents=True)
    forbidden_prefixes = ("libstdc++", "libgcc_s", "libc.so", "libm.so", "libpthread", "libdl.so", "librt.so", "ld-linux", "libresolv")
    all_libs = []
    for ld in lib_dirs:
        for p in ld.rglob("*.so*"):
            if p.is_file():
                all_libs.append(p)
    for p in all_libs:
        if p.name.startswith(forbidden_prefixes):
            continue
        dest = clean_libs / p.name
        if not dest.exists():
            try:
                os.symlink(str(p), str(dest))
            except Exception:
                shutil.copy2(p, dest)
    res["cc_clean_lib_count"] = len(list(clean_libs.glob("*")))
    res["cc_bundled_forbidden_libs"] = sorted({p.name for p in all_libs if p.name.startswith(forbidden_prefixes)})[:20]
    cc_wrapper = WORK / "cutechess-cli"
    cc_wrapper.write_text(
        "#!/bin/bash\n"
        + f'export LD_LIBRARY_PATH="{clean_libs}:$LD_LIBRARY_PATH"\n'
        + 'export QT_QPA_PLATFORM=offscreen\n'
        + f'exec "{cli}" "$@"\n',
        encoding="utf-8",
    )
    cc_wrapper.chmod(cc_wrapper.stat().st_mode | stat.S_IEXEC)
    r, _ = run([str(cc_wrapper), "--help"], timeout=30)
    res["cutechess_help_rc"] = r.returncode
    if r.returncode != 0:
        cc_wrapper.write_text(
            "#!/bin/bash\n"
            + 'export QT_QPA_PLATFORM=offscreen\n'
            + f'exec "{cc_extract / "squashfs-root" / "AppRun"}" "$@"\n',
            encoding="utf-8",
        )
        r, _ = run([str(cc_wrapper), "--help"], timeout=30)
        res["cutechess_help_rc_apprun"] = r.returncode
    print("CUTECHESS_HELP_RC", res["cutechess_help_rc"], "PATH", cli, flush=True)
    if res["cutechess_help_rc"] != 0 and res.get("cutechess_help_rc_apprun", 1) != 0:
        res["cutechess_stderr"] = (r.stderr or "")[-1000:]
        raise RuntimeError("cutechess-cli failed to run")

    # 4b. Preflight maxxen with generated config (uci + isready with timeout)
    sys.path.insert(0, str(repo / "scripts"))
    import run_sprt  # type: ignore
    pre_cfg = repo / "bench" / "results" / "_preflight" / "maxxen_sf.toml"
    run_sprt.make_config(
        pre_cfg, "bench/results/_preflight/stage_a",
        base_config=repo / "config" / "maxxen.toml",
        fusion_mode="stockfish_only", sf_threads=2, sf_hash=128,
        sf_path=str(sf_bin),
        lc0_path=str(repo / "engines" / "lc0" / "onnx-dml" / "lc0.exe"),
        lc0_args=["--backend=onnx-cpu", "--weights=" + str(repo / "engines" / "lc0" / "t1-256x10-distilled-swa-2432500.pb.gz")],
    )
    env_pre = os.environ.copy()
    env_pre["MAXXEN_HOME"] = str(repo)
    t_pre = time.time()
    p = subprocess.Popen([str(maxxen_bin), "--config", str(pre_cfg)],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         text=True, env=env_pre)
    prefore_lines = []
    import threading, queue
    pq: queue.Queue[str] = queue.Queue()
    perr: list[str] = []
    threading.Thread(target=lambda: [pq.put(l.rstrip()) for l in p.stdout] or pq.put("__EOF__"), daemon=True).start()
    threading.Thread(target=lambda: [perr.append(l.rstrip()) for l in p.stderr], daemon=True).start()
    def psend(s):
        p.stdin.write(s + "\n"); p.stdin.flush()
    def pwait(pred, tout):
        deadline = time.time() + tout
        got = []
        while time.time() < deadline:
            try:
                l = pq.get(timeout=0.1)
            except queue.Empty:
                if p.poll() is not None:
                    break
                continue
            if l == "__EOF__":
                break
            got.append(l)
            if pred(l):
                return True, got
        return False, got
    try:
        psend("uci")
        ok1, got1 = pwait(lambda l: l == "uciok", 10)
        t_uci = round(time.time() - t_pre, 2)
        t_pre2 = time.time()
        psend("isready")
        ok2, got2 = pwait(lambda l: l == "readyok", 15)
        t_ready = round(time.time() - t_pre2, 2)
        prefore_lines = got2
        res["preflight"] = {"uciok": ok1, "uci_sec": t_uci, "readyok": ok2, "ready_sec": t_ready,
                            "poll": p.poll(), "stdout_tail": got2[-10:], "stderr_tail": perr[-20:]}
    finally:
        try:
            psend("quit")
        except Exception:
            pass
        try:
            p.wait(timeout=3)
        except Exception:
            p.kill()
    print("PREFLIGHT", json.dumps(res.get("preflight", {})), flush=True)

    # 5. Run 2-game SF-only match via run_sprt
    env = os.environ.copy()
    env["MAXXEN_HOME"] = str(repo)
    cmd = [
        sys.executable, str(repo / "scripts" / "run_sprt.py"),
        "--name", "linux_smoke_sf",
        "--matchup", "sf_baseline",
        "--games", "2", "--tc", "2+0.02", "--concurrency", "1",
        "--book", str(repo / "bench" / "books" / "uho_200.epd"),
        "--cutechess", str(cc_wrapper),
        "--maxxen-exe", str(maxxen_bin),
        "--sf-exe", str(sf_bin),
        "--base-config", str(repo / "config" / "maxxen.toml"),
        "--sf-threads", "2", "--sf-hash", "128",
        "--debug",
    ]
    r, dt = run(cmd, timeout=600, env=env)
    res["match_sec"] = dt
    res["match_rc"] = r.returncode
    res["match_stdout_tail"] = (r.stdout or "")[-2000:]
    res["match_stderr_tail"] = (r.stderr or "")[-1000:]
    cc_log = repo / "bench" / "results" / "linux_smoke_sf" / "cutechess.log"
    if cc_log.is_file():
        res["cutechess_log_tail"] = cc_log.read_text(encoding="utf-8", errors="replace")[-4000:]
    for err_name in ("maxxen_sf_stderr.log", "sf_stderr.log"):
        ep = repo / "bench" / "results" / "linux_smoke_sf" / err_name
        if ep.is_file():
            res[err_name] = ep.read_text(encoding="utf-8", errors="replace")[-1500:]
    print("MATCH_RC", r.returncode, res["match_stdout_tail"], flush=True)
    print("CUTECHESS_LOG_TAIL", res.get("cutechess_log_tail", "")[-2000:], flush=True)

    res["success"] = bool(
        res.get("maxxen_uciok")
        and res.get("sf_uciok")
        and res.get("preflight", {}).get("readyok")
        and r.returncode == 0
    )
    (OUT_DIR / "linux_smoke_result.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    print("LINUX_SMOKE_OK" if res["success"] else "LINUX_SMOKE_FAILED", flush=True)


if __name__ == "__main__":
    main()
