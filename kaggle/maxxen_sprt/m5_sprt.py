"""Kaggle CPU/Linux SPRT & match runner kernel for MAXXEN 1.0.0.

Reusable single-file Kaggle script kernel (id frmaxxen/maxxen-sprt):
  1. Clones public maxxenchess main, builds Linux maxxen (CMake/Ninja).
  2. Copies ranker / books / extra assets from mounted Kaggle datasets.
  3. Downloads SHA-256 verified Stockfish 19 Linux universal + NNUE.
  4. Extracts CuteChess 1.5.1 AppImage with clean shared-lib wrapper.
  5. Optionally builds Lc0 Linux CPU from pinned commit (for hybrid/ablation).
  6. Runs scripts/run_sprt.py for one or more configured matchups.
  7. Copies PGNs, report.json, cutechess.log, configs, stderr logs, and
     staged disagreement logs to /kaggle/working/ and writes m5_sprt_result.json.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import platform
import queue
import re
import shutil
import signal
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path

REPO_URL = "https://github.com/xmanya26911-bit/maxxenchess.git"
DEFAULT_MAXXEN_REF = os.environ.get("MAXXEN_REF", "main")

RANKER_FILE = "maxxen1.0.0.ranker"
RANKER_SHA256 = "4c5e99a1d85f727689413c072636bcb34a866321f91328c560f8821c6710fc5d"

SF_URL = "https://github.com/official-stockfish/Stockfish/releases/download/sf_19/stockfish-linux-x86-64-universal.tar.gz"
SF_SHA256 = "9defc0d4e55d49c65a6d042f3e571a39fcea499ade6dbe741b53b8c65e03611f"
NNUE_URL = "https://media.githubusercontent.com/media/official-stockfish/networks/master/nn-1a298aa575a0.nnue"
NNUE_SHA256 = "1a298aa575a085434d29027978dc36867fe9c5bcea9376654b7a8eba1e52dfc2"
CC_URL = "https://github.com/cutechess/cutechess/releases/download/v1.5.1/Cute_Chess-1.5.1-x86_64.AppImage"

LC0_PINNED_COMMIT = "fbe586b620f4658bbfafb65fc707fb15320125ff"
LC0_T1_URL = "https://storage.lczero.org/files/networks-contrib/t1-256x10-distilled-swa-2432500.pb.gz"
LC0_T1_SHA256 = "bc27a6cae8ad36f2b9a80a6ad9dabb0d6fda25b1e7f481a79bc359e14f563406"
LC0_BT4_URL = "https://huggingface.co/notune/lc0-nets-backup/resolve/main/BT4-1024x15x32h-swa-6147500-policytune-332.pb.gz"
LC0_BT4_SHA256 = "e6ada9d6c4a769bfab3aa0848d82caeb809aa45f83e6c605fc58a31d21bdd618"
ORT_CPU_URL = "https://github.com/microsoft/onnxruntime/releases/download/v1.32.0/onnxruntime-linux-x64-1.32.0.tgz"

OUT_DIR = Path(os.environ.get("MAXXEN_OUT_DIR", "/kaggle/working"))
WORK = Path(os.environ.get("MAXXEN_WORK_DIR", "/tmp/maxxen_sprt"))
INPUT_ROOT = Path(os.environ.get("MAXXEN_INPUT_ROOT", "/kaggle/input"))

# --- BEGIN JOB_SPEC ---
JOB_SPEC = {
    "run_id": "m5_sprt_sf_baseline",
    "maxxen_ref": "main",
    "lc0_mode": "none",
    "lc0_net": "t1-256x10-distilled-swa-2432500.pb.gz",
    "lc0_backend": "onnx-cpu",
    "jobs": [
        {
            "name": "m5_sf_baseline_4g",
            "matchup": "sf_baseline",
            "games": 4,
            "st": 1.0,
            "tc": "10+0.1",
            "concurrency": 1,
            "book": "uho_200.epd",
            "fusion_mode": "stockfish_only",
            "ranker_enabled": True,
            "ranker_weight": 0.25,
            "ranker_threshold": 0.25,
            "sf_threads": 2,
            "sf_hash": 128,
            "log_all": True,
            "debug": True,
            "elo0": 0.0,
            "elo1": 10.0,
            "alpha": 0.05,
            "beta": 0.05,
            "timeout_sec": 1050,
        }
    ],
}
# --- END JOB_SPEC ---


def run(cmd, timeout=1200, env=None, check=False, cwd=None, shell=False):
    t0 = time.time()
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env, cwd=cwd, shell=shell)
    dt = time.time() - t0
    if check and r.returncode != 0:
        raise RuntimeError(
            f"cmd failed rc={r.returncode} ({dt:.1f}s): {cmd}\n"
            f"STDOUT:\n{r.stdout[-2000:]}\nSTDERR:\n{r.stderr[-2000:]}"
        )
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
        [
            "curl", "-L", "--fail", "--retry", "4", "--retry-delay", "3",
            "--connect-timeout", "30", "--max-time", str(timeout),
            "-sS", "-o", str(dest), url,
        ],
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


def detect_hardware() -> dict:
    info: dict = {
        "platform": platform.platform(),
        "python": sys.version.split()[0],
        "cpu_count_os": os.cpu_count(),
    }
    try:
        info["lscpu"] = run(["bash", "-lc", "lscpu | grep -E 'Model name|Socket|Core|Thread|CPU\\(s\\)|Architecture' || true"], timeout=20)[0].stdout.strip().splitlines()
    except Exception as e:
        info["lscpu"] = [f"err: {e}"]
    try:
        mem = Path("/proc/meminfo").read_text(encoding="utf-8", errors="replace")
        m = re.search(r"MemTotal:\s+(\d+)\s+kB", mem)
        info["mem_total_kb"] = int(m.group(1)) if m else None
    except Exception:
        info["mem_total_kb"] = None
    try:
        info["disk_working"] = run(["df", "-h", str(OUT_DIR)], timeout=20)[0].stdout.strip().splitlines()
    except Exception:
        pass
    return info


def load_job_spec() -> dict:
    spec = json.loads(json.dumps(JOB_SPEC))
    # Optional override from mounted dataset or /tmp if a caller provides one.
    for cand in [OUT_DIR / "m5_sprt_job.json"] + (sorted(INPUT_ROOT.rglob("m5_sprt_job*.json")) if INPUT_ROOT.is_dir() else []):
        if cand.is_file():
            spec = json.loads(cand.read_text(encoding="utf-8"))
            print(f"LOADED_JOB_SPEC {cand}", flush=True)
            break
    return spec


def copy_assets(repo: Path, res: dict) -> None:
    (repo / "models").mkdir(parents=True, exist_ok=True)
    (repo / "bench" / "books").mkdir(parents=True, exist_ok=True)
    mounted = sorted(str(p) for p in INPUT_ROOT.rglob("*")) if INPUT_ROOT.is_dir() else []
    res["kaggle_input_files"] = mounted[:80]
    print("KAGGLE_INPUT_FILES", res["kaggle_input_files"], flush=True)

    # Copy ranker + any additional candidate *.ranker models in dataset.
    rankers = list(INPUT_ROOT.rglob("*.ranker")) if INPUT_ROOT.is_dir() else []
    if not any(p.name == RANKER_FILE for p in rankers):
        raise RuntimeError(f"missing asset {RANKER_FILE}; mounted={mounted[:30]}")
    copied_rankers = {}
    for p in rankers:
        if p.is_file() and p.stat().st_size < 50 * 1024 * 1024:
            dst = repo / "models" / p.name
            shutil.copy2(p, dst)
            copied_rankers[p.name] = sha256(dst)
    res["rankers_sha256"] = copied_rankers
    res["ranker_sha256"] = copied_rankers.get(RANKER_FILE)
    res["ranker_sha_match"] = (res["ranker_sha256"] == RANKER_SHA256)

    # Copy all position/book files (*.epd, *.pgn) from dataset into bench/books.
    copied_books = {}
    if INPUT_ROOT.is_dir():
        for ext in ("*.epd", "*.pgn"):
            for p in sorted(INPUT_ROOT.rglob(ext)):
                if p.is_file() and p.stat().st_size <= 200 * 1024 * 1024:
                    dst = repo / "bench" / "books" / p.name
                    if not dst.exists() or dst.stat().st_size != p.stat().st_size:
                        shutil.copy2(p, dst)
                    copied_books[p.name] = {"bytes": dst.stat().st_size, "sha256": sha256(dst)}
    # Also record repo-native books present after clone.
    for p in sorted((repo / "bench" / "books").glob("*.epd")):
        if p.name not in copied_books and p.stat().st_size <= 200 * 1024 * 1024:
            copied_books[p.name] = {"bytes": p.stat().st_size, "sha256": sha256(p), "source": "repo"}
    res["books"] = copied_books

    # Copy any extra position/feature/nnue assets if present in dataset.
    copied_extra = []
    if INPUT_ROOT.is_dir():
        for pat in ("*.pb.gz", "*.onnx", "*.pb", "*.nnue"):
            for p in sorted(INPUT_ROOT.rglob(pat)):
                if p.is_file() and p.stat().st_size <= 500 * 1024 * 1024:
                    target_dir = repo / "engines" / ("stockfish-19" if p.suffix == ".nnue" else "lc0")
                    target_dir.mkdir(parents=True, exist_ok=True)
                    dst = target_dir / p.name
                    if not dst.exists():
                        shutil.copy2(p, dst)
                    copied_extra.append(p.name)
    res["database_extra_models_or_nets"] = copied_extra


def resolve_book(repo: Path, book_name: str) -> Path:
    p = Path(book_name)
    if p.is_file():
        return p
    cand = repo / "bench" / "books" / book_name
    if cand.is_file():
        return cand
    if INPUT_ROOT.is_dir():
        matches = list(INPUT_ROOT.rglob(book_name))
        if matches and matches[0].is_file():
            dst = repo / "bench" / "books" / matches[0].name
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(matches[0], dst)
            return dst
    raise RuntimeError(f"book not found: {book_name}")


def maybe_build_lc0(repo: Path, spec: dict, res: dict) -> Path | None:
    mode = (spec.get("lc0_mode") or "none").lower()
    jobs = spec.get("jobs", [])
    needs_lc0 = mode != "none" or any(
        j.get("matchup") in ("ablation_ranker", "maxxen_vs_lc0")
        or (j.get("matchup") == "maxxen_vs_sf" and (j.get("fusion_mode") or "hybrid") == "hybrid")
        for j in jobs
    )
    if not needs_lc0:
        res["lc0"] = {"mode": "none", "enabled": False}
        return None
    if mode == "none":
        mode = "onnx_cpu"

    info: dict = {"mode": mode, "pinned_commit": LC0_PINNED_COMMIT}
    if not shutil.which("meson"):
        run([sys.executable, "-m", "pip", "install", "-q", "meson"], timeout=600, check=True)
    info["meson_version"] = run(["meson", "--version"], timeout=30)[0].stdout.strip()

    lc0_dir = WORK / "lc0"
    if lc0_dir.exists():
        shutil.rmtree(lc0_dir)
    run(["git", "clone", "https://github.com/LeelaChessZero/lc0.git", str(lc0_dir)], timeout=600, check=True)
    run(["git", "-C", str(lc0_dir), "fetch", "--depth", "1", "origin", LC0_PINNED_COMMIT], timeout=300, check=True)
    run(["git", "-C", str(lc0_dir), "checkout", LC0_PINNED_COMMIT], timeout=120, check=True)
    info["checked_out"] = run(["git", "-C", str(lc0_dir), "rev-parse", "HEAD"], timeout=30)[0].stdout.strip()

    build_dir = lc0_dir / "build" / "release"
    ort_dir = None
    extra_ld = []
    if mode == "onnx_cpu":
        ort_tgz = WORK / "ort_cpu.tgz"
        download(ORT_CPU_URL, ort_tgz, timeout=600)
        run(["tar", "-xzf", str(ort_tgz), "-C", str(WORK)], timeout=180, check=True)
        cands = sorted(WORK.glob("onnxruntime-linux-x64-*"))
        if not cands:
            raise RuntimeError("ONNX Runtime CPU extraction failed")
        ort_dir = cands[0]
        setup_cmd = [
            "meson", "setup", str(build_dir),
            "-Dbuildtype=release", "-Dcutlass=false", "-Dcudnn=false",
            "-Dispc=false", "-Dopenblas=false", "-Dblas=false", "-Dgtest=false",
            "-Donnx=true",
            f"-Donnx_libdir={ort_dir / 'lib'}",
            f"-Donnx_include={ort_dir / 'include'}",
        ]
        extra_ld.append(str(ort_dir / "lib"))
    elif mode == "openblas":
        if not Path("/usr/lib/x86_64-linux-gnu/libopenblas.so").exists():
            run(["apt-get", "update", "-qq"], timeout=600)
            run(["apt-get", "install", "-y", "-qq", "libopenblas-dev"], timeout=600, check=True)
        setup_cmd = [
            "meson", "setup", str(build_dir),
            "-Dbuildtype=release", "-Dcutlass=false", "-Dcudnn=false",
            "-Dispc=false", "-Donnx=false", "-Dopenblas=true", "-Dblas=true", "-Dgtest=false",
        ]
    else:
        raise RuntimeError(f"unsupported lc0_mode: {mode}")

    r1, dt1 = run(setup_cmd, timeout=600, cwd=str(lc0_dir))
    info["setup_cmd"] = setup_cmd
    info["setup_sec"] = dt1
    if r1.returncode != 0:
        info["setup_err"] = (r1.stdout + "\n" + r1.stderr)[-3000:]
        raise RuntimeError(f"Lc0 meson setup failed: {info['setup_err'][-800:]}")
    r2, dt2 = run(["ninja", "-C", str(build_dir)], timeout=1200, cwd=str(lc0_dir))
    info["build_sec"] = dt2
    if r2.returncode != 0:
        info["build_err"] = (r2.stdout + "\n" + r2.stderr)[-3000:]
        raise RuntimeError(f"Lc0 ninja build failed: {info['build_err'][-800:]}")
    lc0_bin = build_dir / "lc0"
    if not lc0_bin.is_file():
        raise RuntimeError("Lc0 binary missing after build")
    info["lc0_bin"] = str(lc0_bin)
    info["lc0_bin_sha256"] = sha256(lc0_bin)

    # Download verified net (T1 smoke/distilled or BT4).
    net_name = spec.get("lc0_net", "t1-256x10-distilled-swa-2432500.pb.gz")
    nets_dir = repo / "engines" / "lc0"
    nets_dir.mkdir(parents=True, exist_ok=True)
    net_path = nets_dir / net_name
    if net_name == "t1-256x10-distilled-swa-2432500.pb.gz":
        net_url, net_sha, max_t = LC0_T1_URL, LC0_T1_SHA256, 900
    elif net_name == "BT4-1024x15x32h-swa-6147500-policytune-332.pb.gz":
        net_url, net_sha, max_t = LC0_BT4_URL, LC0_BT4_SHA256, 1800
    else:
        raise RuntimeError(f"unknown lc0_net: {net_name}")
    if not net_path.is_file():
        download(net_url, net_path, timeout=max_t)
    actual_sha = sha256(net_path)
    info["net_file"] = net_name
    info["net_path"] = str(net_path)
    info["net_sha256"] = actual_sha
    if actual_sha != net_sha:
        raise RuntimeError(f"Lc0 net sha mismatch: {actual_sha} != {net_sha}")

    # Wrapper script so LD_LIBRARY_PATH (ORT CPU) is always available to Lc0.
    wrapper = WORK / "lc0_wrapper"
    ld_prefix = (":".join(extra_ld) + ":") if extra_ld else ""
    wrapper.write_text(
        "#!/bin/bash\n"
        + f'export LD_LIBRARY_PATH="{ld_prefix}$LD_LIBRARY_PATH"\n'
        + f'exec "{lc0_bin}" "$@"\n',
        encoding="utf-8",
    )
    wrapper.chmod(wrapper.stat().st_mode | stat.S_IEXEC)
    info["wrapper"] = str(wrapper)
    res["lc0"] = info
    return wrapper


def preflight_config(repo: Path, maxxen_bin: Path, sf_bin: Path, lc0_exe: Path | None, lc0_backend: str, lc0_weights: Path, res: dict) -> dict:
    sys.path.insert(0, str(repo / "scripts"))
    import run_sprt  # type: ignore

    pre_cfg = repo / "bench" / "results" / "_preflight" / "maxxen_sf.toml"
    lc0_args = None
    fusion_mode = "stockfish_only"
    if lc0_exe:
        lc0_args = [f"--backend={lc0_backend}", f"--weights={lc0_weights}"]
        fusion_mode = "hybrid"
    run_sprt.make_config(
        pre_cfg,
        "bench/results/_preflight/stage_a",
        base_config=repo / "config" / "maxxen.toml",
        fusion_mode=fusion_mode,
        sf_threads=2,
        sf_hash=128,
        sf_path=str(sf_bin),
        lc0_path=str(lc0_exe) if lc0_exe else str(repo / "engines" / "lc0" / "lc0"),
        lc0_args=lc0_args,
        lc0_weights=str(lc0_weights) if lc0_exe else None,
    )
    env_pre = os.environ.copy()
    env_pre["MAXXEN_HOME"] = str(repo)
    t_pre = time.time()
    p = subprocess.Popen(
        [str(maxxen_bin), "--config", str(pre_cfg)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, env=env_pre,
    )
    pq: queue.Queue[str] = queue.Queue()
    perr: list[str] = []
    threading.Thread(target=lambda: [pq.put(l.rstrip()) for l in p.stdout] or pq.put("__EOF__"), daemon=True).start()
    threading.Thread(target=lambda: [perr.append(l.rstrip()) for l in p.stderr], daemon=True).start()

    def psend(s):
        p.stdin.write(s + "\n")
        p.stdin.flush()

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

    pre: dict = {}
    try:
        psend("uci")
        ok1, got1 = pwait(lambda l: l == "uciok", 10)
        t_uci = round(time.time() - t_pre, 2)
        t_pre2 = time.time()
        psend("isready")
        ok2, got2 = pwait(lambda l: l == "readyok", 120 if lc0_exe else 15)
        t_ready = round(time.time() - t_pre2, 2)
        pre = {
            "mode": fusion_mode,
            "uciok": ok1, "uci_sec": t_uci,
            "readyok": ok2, "ready_sec": t_ready,
            "poll": p.poll(),
            "stdout_tail": got2[-10:],
            "stderr_tail": perr[-20:],
        }
    finally:
        try:
            psend("quit")
        except Exception:
            pass
        try:
            p.wait(timeout=3)
        except Exception:
            p.kill()
    print("PREFLIGHT", json.dumps(pre), flush=True)
    res["preflight"] = pre
    return pre


def collect_job_artifacts(repo: Path, name: str, out_dir: Path, res: dict) -> tuple[dict, list[str]]:
    copied: list[str] = []
    run_archive_dir = OUT_DIR / "runs" / name
    run_archive_dir.mkdir(parents=True, exist_ok=True)
    if not out_dir.is_dir():
        res.setdefault("copied_files", [])
        return res, copied

    # Copy all regular files from out_dir (non-disagreement files top-level prefixed)
    for p in sorted(out_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(out_dir)
        # Preserve directory structure inside /kaggle/working/runs/<name>/
        dst_tree = run_archive_dir / rel
        dst_tree.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, dst_tree)
        # Also place key files at top-level of /kaggle/working/ for easy download.
        if len(rel.parts) == 1 or p.name in ("report.json", "cutechess.log") or p.suffix in (".pgn", ".toml") or p.name.endswith("_stderr.log"):
            flat_name = f"{name}_{p.name}" if p.name != f"{name}.pgn" else p.name
            dst_flat = OUT_DIR / flat_name
            shutil.copy2(p, dst_flat)
            copied.append(dst_flat.name)
        if p.suffix == ".jsonl" and "disagreements" in str(p):
            # Also gzip combined/prefixed disagreement log at top level.
            gz_path = OUT_DIR / f"{name}_{p.stem}.jsonl.gz"
            with p.open("rb") as src_f, gzip.open(gz_path, "wb", compresslevel=6) as gz_f:
                shutil.copyfileobj(src_f, gz_f)
            copied.append(gz_path.name)
            copied.append(str(dst_tree.relative_to(OUT_DIR)))
    res["copied_files"] = sorted(set(copied))
    return res, res["copied_files"]


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)
    spec = load_job_spec()
    run_id = spec.get("run_id", "m5_sprt")
    res: dict = {
        "run_id": run_id,
        "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "job_spec": spec,
        "hardware": detect_hardware(),
    }
    print("HARDWARE", json.dumps(res["hardware"]), flush=True)

    # 1. Tool check/install
    missing = [t for t in ("git", "cmake", "ninja", "g++", "curl") if not shutil.which(t)]
    if missing:
        run(["apt-get", "update", "-qq"], timeout=600)
        run(["apt-get", "install", "-y", "-qq", "git", "cmake", "ninja-build", "g++", "curl", "ca-certificates"], timeout=900, check=True)
    ver, _ = run(["bash", "-lc", "g++ --version | head -1; cmake --version | head -1; ninja --version"], timeout=60)
    res["tool_versions"] = ver.stdout.strip().splitlines()

    # 2. Clone & build maxxen
    repo = WORK / "maxxenchess"
    if repo.exists():
        shutil.rmtree(repo)
    ref = spec.get("maxxen_ref") or DEFAULT_MAXXEN_REF
    run(["git", "clone", "--depth", "1", "--branch", ref, REPO_URL, str(repo)], timeout=600, check=True)
    rev, _ = run(["git", "-C", str(repo), "rev-parse", "HEAD"], timeout=30, check=True)
    res["repo_commit"] = rev.stdout.strip()
    print("REPO_COMMIT", res["repo_commit"], flush=True)

    copy_assets(repo, res)
    print("ASSETS_RANKER", res.get("ranker_sha256"), "MATCH", res.get("ranker_sha_match"), "BOOKS", list(res.get("books", {}).keys()), flush=True)

    r, dt = run(["cmake", "-S", str(repo), "-B", str(repo / "build"), "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release"], timeout=300, check=True)
    res["cmake_sec"] = dt
    r, dt = run(["cmake", "--build", str(repo / "build")], timeout=900, check=True)
    res["build_sec"] = dt
    maxxen_bin = repo / "build" / "maxxen-1.0.0"
    if not maxxen_bin.is_file():
        raise RuntimeError("maxxen binary missing")
    bin_p = subprocess.Popen(
        [str(maxxen_bin), "--config", str(repo / "config" / "maxxen.toml")],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    bin_p.stdin.write("uci\nquit\n")
    bin_p.stdin.flush()
    out, err = bin_p.communicate(timeout=15)
    res["maxxen_uciok"] = "uciok" in out
    print("MAXXEN_UCI", res["maxxen_uciok"], "ERR", err[-300:], flush=True)

    # 3. Stockfish 19 Linux + NNUE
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
    if not nnue_path.is_file():
        download(NNUE_URL, nnue_path, timeout=900)
    nnue_sha = sha256(nnue_path)
    res["nnue_sha256"] = nnue_sha
    if nnue_sha != NNUE_SHA256:
        raise RuntimeError(f"NNUE sha mismatch {nnue_sha}")
    p = subprocess.Popen(
        [str(sf_bin)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, cwd=str(sf_bin.parent),
    )
    p.stdin.write("uci\ngo depth 8\nquit\n")
    p.stdin.flush()
    out, err = p.communicate(timeout=30)
    res["sf_uciok"] = "uciok" in out and "bestmove " in out
    res["sf_depth8_bestmove"] = [l for l in out.splitlines() if l.startswith("bestmove")]
    print("SF_UCIOK", res["sf_uciok"], res["sf_depth8_bestmove"], flush=True)

    # 4. CuteChess AppImage + clean-libs wrapper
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
        raise RuntimeError("cutechess-cli not found in AppImage")
    lib_dirs = [p for p in [cc_extract / "squashfs-root" / "usr" / "lib", cc_extract / "squashfs-root" / "lib"] if p.is_dir()]
    clean_libs = WORK / "cc_clean_libs"
    if clean_libs.exists():
        shutil.rmtree(clean_libs)
    clean_libs.mkdir(parents=True)
    forbidden_prefixes = ("libstdc++", "libgcc_s", "libc.so", "libm.so", "libpthread", "libdl.so", "librt.so", "ld-linux", "libresolv")
    all_libs = [p for ld in lib_dirs for p in ld.rglob("*.so*") if p.is_file()]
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
    cc_wrapper = WORK / "cutechess-cli"
    cc_wrapper.write_text(
        "#!/bin/bash\n"
        + f'export LD_LIBRARY_PATH="{clean_libs}:$LD_LIBRARY_PATH"\n'
        + "export QT_QPA_PLATFORM=offscreen\n"
        + f'exec "{cli}" "$@"\n',
        encoding="utf-8",
    )
    cc_wrapper.chmod(cc_wrapper.stat().st_mode | stat.S_IEXEC)
    r, _ = run([str(cc_wrapper), "--help"], timeout=30)
    res["cutechess_help_rc"] = r.returncode
    if r.returncode != 0:
        cc_wrapper.write_text(
            "#!/bin/bash\n"
            + "export QT_QPA_PLATFORM=offscreen\n"
            + f'exec "{cc_extract / "squashfs-root" / "AppRun"}" "$@"\n',
            encoding="utf-8",
        )
        r, _ = run([str(cc_wrapper), "--help"], timeout=30)
        res["cutechess_help_rc_apprun"] = r.returncode
    print("CUTECHESS_HELP_RC", res["cutechess_help_rc"], "PATH", cli, flush=True)
    if res["cutechess_help_rc"] != 0 and res.get("cutechess_help_rc_apprun", 1) != 0:
        res["cutechess_stderr"] = (r.stderr or "")[-1000:]
        raise RuntimeError("cutechess-cli failed to run")

    # 5. Optional Lc0 Linux CPU build
    lc0_wrapper = maybe_build_lc0(repo, spec, res)
    lc0_backend = spec.get("lc0_backend", "onnx-cpu")
    lc0_net_name = spec.get("lc0_net", "t1-256x10-distilled-swa-2432500.pb.gz")
    lc0_weights = repo / "engines" / "lc0" / lc0_net_name
    lc0_exe_arg = lc0_wrapper if lc0_wrapper else (repo / "engines" / "lc0" / "lc0")

    # 6. Preflight maxxen
    pre = preflight_config(repo, maxxen_bin, sf_bin, lc0_wrapper, lc0_backend, lc0_weights, res)

    # 7. Run requested jobs
    env = os.environ.copy()
    env["MAXXEN_HOME"] = str(repo)
    job_results = []
    all_ok = bool(res.get("maxxen_uciok") and res.get("sf_uciok") and pre.get("readyok"))

    for j in spec.get("jobs", []):
        name = j["name"]
        matchup = j["matchup"]
        book_path = resolve_book(repo, j.get("book", "uho_200.epd"))
        cmd = [
            sys.executable, str(repo / "scripts" / "run_sprt.py"),
            "--name", name,
            "--matchup", matchup,
            "--games", str(j.get("games", 4)),
            "--concurrency", str(j.get("concurrency", 1)),
            "--book", str(book_path),
            "--cutechess", str(cc_wrapper),
            "--maxxen-exe", str(maxxen_bin),
            "--sf-exe", str(sf_bin),
            "--base-config", str(repo / "config" / "maxxen.toml"),
            "--sf-threads", str(j.get("sf_threads", 2)),
            "--sf-hash", str(j.get("sf_hash", 128)),
            "--lc0-exe", str(lc0_exe_arg),
            "--lc0-backend", j.get("lc0_backend", lc0_backend),
            "--lc0-weights", str(lc0_weights),
            "--lc0-threads", str(j.get("lc0_threads", 2)),
            "--lc0-minibatch", str(j.get("lc0_minibatch", 1)),
            "--elo0", str(j.get("elo0", 0.0)),
            "--elo1", str(j.get("elo1", 10.0)),
            "--alpha", str(j.get("alpha", 0.05)),
            "--beta", str(j.get("beta", 0.05)),
            "--fusion-mode", j.get("fusion_mode", "hybrid"),
            "--ranker-weight", str(j.get("ranker_weight", 0.25)),
            "--ranker-threshold", str(j.get("ranker_threshold", 0.25)),
        ]
        if j.get("ranker_enabled", True):
            cmd.append("--ranker-enabled")
        if j.get("ranker_model"):
            cmd += ["--ranker-model", str(j["ranker_model"])]
        if j.get("log_all"):
            cmd.append("--log-all")
        if j.get("debug"):
            cmd.append("--debug")
        if float(j.get("st", 0.0)) > 0:
            cmd += ["--st", str(j["st"])]
        else:
            cmd += ["--tc", str(j.get("tc", "10+0.1"))]

        timeout_sec = int(j.get("timeout_sec", 780))
        print(f"RUN_JOB name={name} matchup={matchup} timeout_sec={timeout_sec} cmd={' '.join(cmd)}", flush=True)
        t0 = time.time()
        timed_out = False
        proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            env=env, start_new_session=True,
        )
        try:
            p_out, p_err = proc.communicate(timeout=timeout_sec)
            rc = proc.returncode
            stdout_tail = (p_out or "")[-4000:]
            stderr_tail = (p_err or "")[-2000:]
        except subprocess.TimeoutExpired:
            timed_out = True
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
            try:
                p_out, p_err = proc.communicate(timeout=5)
            except Exception:
                p_out, p_err = "", ""
            rc = -9
            stdout_tail = (p_out or "")[-4000:]
            stderr_tail = (p_err or "")[-2000:]
        elapsed = round(time.time() - t0, 2)
        out_dir = repo / "bench" / "results" / name
        jres: dict = {
            "name": name,
            "matchup": matchup,
            "args": j,
            "elapsed_sec": elapsed,
            "returncode": rc,
            "timed_out": timed_out,
            "stdout_tail": stdout_tail,
            "stderr_tail": stderr_tail,
        }
        rep_path = out_dir / "report.json"
        if rep_path.is_file():
            try:
                jres["report"] = json.loads(rep_path.read_text(encoding="utf-8"))
            except Exception as e:
                jres["report_parse_error"] = repr(e)
        cc_log = out_dir / "cutechess.log"
        if cc_log.is_file():
            jres["cutechess_log_tail"] = cc_log.read_text(encoding="utf-8", errors="replace")[-4000:]
        for err_p in sorted(out_dir.glob("*_stderr.log")):
            jres[err_p.name] = err_p.read_text(encoding="utf-8", errors="replace")[-1500:]
        collect_job_artifacts(repo, name, out_dir, jres)

        jres["ok"] = bool(
            not timed_out
            and rc == 0
            and jres.get("report", {}).get("pgn_games") == int(j.get("games", 4))
        )
        job_results.append(jres)
        all_ok = all_ok and jres["ok"]
        print(
            f"JOB_DONE name={name} rc={rc} elapsed={elapsed}s ok={jres['ok']} "
            f"pgn_games={jres.get('report', {}).get('pgn_games')} "
            f"scores={jres.get('report', {}).get('engine_a_raw_scores')}",
            flush=True,
        )

    res["jobs"] = job_results
    res["success"] = bool(all_ok)
    res["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    result_path = OUT_DIR / "m5_sprt_result.json"
    result_path.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    print("M5_SPRT_OK" if res["success"] else "M5_SPRT_FAILED", flush=True)
    return 0 if res["success"] else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        err = {"success": False, "unhandled_exception": repr(exc), "finished_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        try:
            OUT_DIR.mkdir(parents=True, exist_ok=True)
            (OUT_DIR / "m5_sprt_result.json").write_text(json.dumps(err, indent=2) + "\n", encoding="utf-8")
        except Exception:
            pass
        print("M5_SPRT_ERROR", repr(exc), flush=True)
        raise
