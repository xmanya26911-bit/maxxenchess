"""Kaggle T4 CUDA deep BT4 Lc0 MultiPV labeling pipeline - round 3 (M7 wave 1).

Uses a single Lc0 GPU context (`cuda-fp16` primary, 1000 ms/move, Threads=2,
MinibatchSize=16, MultiPV=3, 1 worker) with the exact same configuration as
`maxxen-bt4-label-deep` v1 / deep2 so round-3 labels are distribution-compatible
with prior deep shards.
Records GPU visibility (nvidia-smi -L + GPU list + optional CUDA_VISIBLE_DEVICES
0/1 Lc0 pinning probe) in deep_bt4_label_round3_result.json.
Processes m6round03_4000 (oracle_q_m6round03_4000_sf12_p16, 3,987 recs).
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
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path

PINNED_COMMIT = "fbe586b620f4658bbfafb65fc707fb15320125ff"
BT4_URL = "https://huggingface.co/notune/lc0-nets-backup/resolve/main/BT4-1024x15x32h-swa-6147500-policytune-332.pb.gz"
BT4_SIZE = 382645315
BT4_SHA256 = "e6ada9d6c4a769bfab3aa0848d82caeb809aa45f83e6c605fc58a31d21bdd618"
ORT_URL_CUDA12 = "https://github.com/microsoft/onnxruntime/releases/download/v1.32.0/onnxruntime-linux-x64-gpu_cuda12-1.32.0.tgz"
ORT_URL_CUDA13 = "https://github.com/microsoft/onnxruntime/releases/download/v1.32.0/onnxruntime-linux-x64-gpu_cuda13-1.32.0.tgz"

REPO_URL = "https://github.com/xmanya26911-bit/maxxenchess.git"
MAXXEN_REF = os.environ.get("MAXXEN_REF", "main")
SF_URL = "https://github.com/official-stockfish/Stockfish/releases/download/sf_19/stockfish-linux-x86-64-universal.tar.gz"
SF_SHA256 = "9defc0d4e55d49c65a6d042f3e571a39fcea499ade6dbe741b53b8c65e03611f"
NNUE_URL = "https://media.githubusercontent.com/media/official-stockfish/networks/master/nn-1a298aa575a0.nnue"
NNUE_SHA256 = "1a298aa575a085434d29027978dc36867fe9c5bcea9376654b7a8eba1e52dfc2"

INPUT_ROOT = Path("/kaggle/input")
OUT_DIR = Path("/kaggle/working")
WORK = Path("/tmp/maxxen_bt4_deep3")
RESULT_PATH = OUT_DIR / "deep_bt4_label_round3_result.json"

SHARDS = [
    {
        "name": "m6round03_4000",
        "patterns": ["oracle_q_m6round03_4000_sf12_p16.jsonl.gz", "oracle_q_m6round03_4000_sf12_p16.jsonl"],
        "out_name": "oracle_q_m6round03_4000_bt4_deep.jsonl.gz",
        "expected_records": 3987,
        "expected_gz_sha256": "8f9c55882bee601d61abee5a9779539d415c86f7903fca348812433a6f88389f",
        "expected_plain_sha256": "a47bec346ee0c3d8db9993a3701ddcd57ae3f497c2c6e1a4c312534326a706d4",
        "probe_depth": 16,
        "timeout_sec": 10800,
    },
]


def run(cmd, timeout=1200, env=None, check=False, cwd=None):
    t0 = time.time()
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env, cwd=cwd)
    dt = time.time() - t0
    if check and r.returncode != 0:
        raise RuntimeError(
            f"command failed rc={r.returncode} ({dt:.1f}s): {' '.join(map(str, cmd))}\n"
            f"STDOUT:\n{r.stdout[-2000:]}\nSTDERR:\n{r.stderr[-2000:]}"
        )
    return r


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def download(url: str, dest: Path, max_time=1800):
    dest.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(
        [
            "curl", "-L", "--fail", "--retry", "4", "--retry-delay", "3",
            "--connect-timeout", "30", "--max-time", str(max_time), "-sS", "-o", str(dest), url,
        ],
        capture_output=True, text=True,
    )
    if r.returncode != 0:
        raise RuntimeError(f"download failed {url}: rc={r.returncode} {r.stderr[:500]}")


def detect_cuda() -> dict:
    info = {}
    nvcc = shutil.which("nvcc")
    if not nvcc and Path("/usr/local/cuda/bin/nvcc").exists():
        nvcc = "/usr/local/cuda/bin/nvcc"
    info["nvcc"] = nvcc
    if nvcc:
        r = subprocess.run([nvcc, "--version"], capture_output=True, text=True, timeout=30)
        info["nvcc_version"] = (r.stdout or r.stderr).strip()
        m = re.search(r"release\s+(\d+)\.(\d+)", info["nvcc_version"])
        info["cuda_major"] = int(m.group(1)) if m else None
    try:
        r = subprocess.run(["nvidia-smi", "-L"], capture_output=True, text=True, timeout=30)
        info["nvidia_smi_L"] = [l.strip() for l in (r.stdout or "").splitlines() if l.strip()]
    except Exception as e:
        info["nvidia_smi_L"] = [f"err: {e}"]
    try:
        r = subprocess.run(
            ["nvidia-smi", "--query-gpu=index,name,memory.total,driver_version,uuid", "--format=csv,noheader"],
            capture_output=True, text=True, timeout=30,
        )
        info["nvidia_smi_gpu"] = r.stdout.strip()
        info["gpu_list"] = [l.strip() for l in (r.stdout or "").splitlines() if l.strip()]
        info["gpu_count"] = len(info["gpu_list"])
    except Exception as e:
        info["nvidia_smi_gpu"] = f"err: {e}"
        info["gpu_list"] = []
        info["gpu_count"] = 0
    info["cuda_visible_devices"] = os.environ.get("CUDA_VISIBLE_DEVICES")
    try:
        import torch
        info["torch"] = torch.__version__
        info["torch_cuda"] = torch.version.cuda
        info["torch_device_count"] = torch.cuda.device_count() if torch.cuda.is_available() else 0
        info["torch_device"] = torch.cuda.get_device_name(0) if torch.cuda.is_available() else None
    except Exception as e:
        info["torch"] = f"unavailable: {e}"
    return info


def patch_one(text: str, old: str, new: str, label: str) -> str:
    if new in text:
        print(f"PATCH already applied: {label}", flush=True)
        return text
    if old not in text:
        raise RuntimeError(f"PATCH target not found: {label}")
    print(f"PATCH applied: {label}", flush=True)
    return text.replace(old, new, 1)


def patch_scripts(repo: Path) -> None:
    ol_path = repo / "scripts" / "oracle_label.py"
    lc_path = repo / "scripts" / "label_lc0.py"
    ol_txt = ol_path.read_text(encoding="utf-8")
    lc_txt = lc_path.read_text(encoding="utf-8")
    already = (
        "MAXXEN_HOME" in ol_txt
        and "--sf-exe" in ol_txt
        and "sf_exe" in ol_txt
        and "MAXXEN_HOME" in lc_txt
        and "--sf-exe" in lc_txt
        and "args.sf_exe" in lc_txt
    )
    if already:
        print("PATCHES_ALREADY_PRESENT (skip)", flush=True)
        run([sys.executable, "-m", "py_compile", str(ol_path), str(lc_path)], timeout=60, check=True)
        return

    ol_txt = patch_one(ol_txt, "import math\nimport shutil\n", "import math\nimport os\nimport shutil\n", "oracle_label import os")
    ol_txt = patch_one(
        ol_txt,
        'HOME = Path(r"D:\\MAXXENCHESS")\nsys.path.insert(0, str(HOME / "tools" / "pylibs"))\n',
        'HOME = Path(os.environ.get("MAXXEN_HOME", r"D:\\MAXXENCHESS"))\n'
        'if (HOME / "tools" / "pylibs").is_dir():\n'
        '    sys.path.insert(0, str(HOME / "tools" / "pylibs"))\n',
        "oracle_label HOME env",
    )
    ol_txt = patch_one(
        ol_txt,
        'SF_EXE = HOME / "engines" / "stockfish-19" / "stockfish.exe"\nSYZYGY_DIR = HOME / "bench" / "syzygy"\n',
        'SF_EXE = Path(os.environ.get("MAXXEN_SF_EXE", str(HOME / "engines" / "stockfish-19" / "stockfish.exe")))\n'
        'SYZYGY_DIR = Path(os.environ.get("MAXXEN_SYZYGY_DIR", str(HOME / "bench" / "syzygy")))\n',
        "oracle_label SF_EXE/SYZYGY_DIR env",
    )
    ol_txt = patch_one(
        ol_txt,
        "def init_worker(syzygy_dir: str, threads: int, hash_mb: int):\n"
        "    global _ENGINE, _TB\n"
        "    _ENGINE = chess.engine.SimpleEngine.popen_uci(str(SF_EXE))\n",
        "def init_worker(syzygy_dir: str, threads: int, hash_mb: int, sf_exe: str | None = None):\n"
        "    global _ENGINE, _TB\n"
        "    exe_path = Path(sf_exe) if sf_exe else SF_EXE\n"
        "    _ENGINE = chess.engine.SimpleEngine.popen_uci(str(exe_path))\n",
        "oracle_label init_worker sf_exe",
    )
    ol_txt = patch_one(
        ol_txt,
        "    init_worker(args.syzygy_dir, args.sf_threads, args.sf_hash)\n",
        '    init_worker(args.syzygy_dir, args.sf_threads, args.sf_hash, getattr(args, "sf_exe", None))\n',
        "oracle_label process_shard init_worker",
    )
    ol_txt = patch_one(
        ol_txt,
        '    ap.add_argument("--syzygy-dir", default=str(SYZYGY_DIR))\n'
        '    ap.add_argument("--max-positions", type=int, default=0)\n',
        '    ap.add_argument("--syzygy-dir", default=str(SYZYGY_DIR))\n'
        '    ap.add_argument("--sf-exe", default=str(SF_EXE))\n'
        '    ap.add_argument("--max-positions", type=int, default=0)\n',
        "oracle_label --sf-exe arg",
    )
    ol_txt = patch_one(
        ol_txt,
        '                "--syzygy-dir", args.syzygy_dir, "--max-positions", str(args.max_positions),\n',
        '                "--syzygy-dir", args.syzygy_dir, "--sf-exe", args.sf_exe, "--max-positions", str(args.max_positions),\n',
        "oracle_label worker --sf-exe",
    )
    ol_path.write_text(ol_txt, encoding="utf-8")

    lc_txt = patch_one(lc_txt, "import json\nimport queue\n", "import json\nimport os\nimport queue\n", "label_lc0 import os")
    lc_txt = patch_one(
        lc_txt,
        'HOME = Path(r"D:\\MAXXENCHESS")\n'
        "SCRIPT_DIR = Path(__file__).resolve().parent\n"
        'sys.path.insert(0, str(HOME / "tools" / "pylibs"))\n'
        "sys.path.insert(0, str(SCRIPT_DIR))\n",
        'HOME = Path(os.environ.get("MAXXEN_HOME", r"D:\\MAXXENCHESS"))\n'
        "SCRIPT_DIR = Path(__file__).resolve().parent\n"
        'if (HOME / "tools" / "pylibs").is_dir():\n'
        '    sys.path.insert(0, str(HOME / "tools" / "pylibs"))\n'
        "if str(SCRIPT_DIR) not in sys.path:\n"
        "    sys.path.insert(0, str(SCRIPT_DIR))\n",
        "label_lc0 HOME env",
    )
    lc_txt = patch_one(
        lc_txt,
        "    ol.init_worker(args.syzygy_dir, args.sf_threads, args.sf_hash)\n",
        "    ol.init_worker(args.syzygy_dir, args.sf_threads, args.sf_hash, args.sf_exe)\n",
        "label_lc0 init_worker sf_exe",
    )
    lc_txt = patch_one(
        lc_txt,
        '    ap.add_argument("--syzygy-dir", default=str(HOME / "bench" / "syzygy"))\n'
        '    ap.add_argument("--sf-threads", type=int, default=1)\n',
        '    ap.add_argument("--syzygy-dir", default=str(ol.SYZYGY_DIR))\n'
        '    ap.add_argument("--sf-exe", default=str(ol.SF_EXE))\n'
        '    ap.add_argument("--sf-threads", type=int, default=1)\n',
        "label_lc0 --sf-exe arg",
    )
    lc_txt = patch_one(
        lc_txt,
        '                "--probe-depth", str(args.probe_depth), "--syzygy-dir", args.syzygy_dir,\n'
        '                "--sf-threads", str(args.sf_threads), "--sf-hash", str(args.sf_hash),\n',
        '                "--probe-depth", str(args.probe_depth), "--syzygy-dir", args.syzygy_dir,\n'
        '                "--sf-exe", args.sf_exe,\n'
        '                "--sf-threads", str(args.sf_threads), "--sf-hash", str(args.sf_hash),\n',
        "label_lc0 worker --sf-exe",
    )
    lc_path.write_text(lc_txt, encoding="utf-8")

    run([sys.executable, "-m", "py_compile", str(ol_path), str(lc_path)], timeout=60, check=True)
    print("PATCHED_SCRIPTS_OK", flush=True)


def run_lc0_backend(lc0_bin: Path, backend: str, net_path: Path, env: dict, movetime_ms: int = 1500) -> dict:
    cmd = [str(lc0_bin), f"--backend={backend}", f"--weights={net_path}"]
    res = {"backend": backend, "ok": False}
    t0 = time.time()
    try:
        p = subprocess.Popen(
            cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, bufsize=1, env=env,
        )
    except Exception as e:
        res["error"] = f"spawn failed: {e}"
        return res

    q: queue.Queue[str] = queue.Queue()
    err_lines: list[str] = []

    def rd_out():
        for line in p.stdout:
            q.put(line.rstrip("\r\n"))
        q.put("__EOF__")

    def rd_err():
        for line in p.stderr:
            err_lines.append(line.rstrip("\r\n"))

    threading.Thread(target=rd_out, daemon=True).start()
    threading.Thread(target=rd_err, daemon=True).start()

    def send(line):
        p.stdin.write(line + "\n")
        p.stdin.flush()

    def wait_for(pred, timeout):
        lines = []
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                line = q.get(timeout=min(0.25, max(0.01, deadline - time.time())))
            except queue.Empty:
                if p.poll() is not None:
                    break
                continue
            lines.append(line)
            if line == "__EOF__":
                return False, lines
            if pred(line):
                return True, lines
        return False, lines

    try:
        send("uci")
        ok, lines = wait_for(lambda l: l == "uciok", 30)
        res["uciok"] = ok
        if not ok:
            res["error"] = "no uciok"
            res["stderr_tail"] = err_lines[-20:]
            res["stdout_tail"] = lines[-20:]
            return res

        send("setoption name Threads value 2")
        send("setoption name MultiPV value 3")
        send("setoption name UCI_ShowWDL value true")
        send("setoption name ScoreType value centipawn")
        send("setoption name MinibatchSize value 16")
        t_ready = time.time()
        send("isready")
        ok, lines = wait_for(lambda l: l == "readyok", 180)
        res["isready_sec"] = round(time.time() - t_ready, 2)
        res["readyok"] = ok
        if not ok:
            res["error"] = "no readyok"
            res["stderr_tail"] = err_lines[-30:]
            res["stdout_tail"] = lines[-20:]
            return res

        send("position startpos")
        t_go = time.time()
        send(f"go movetime {movetime_ms}")
        ok, lines = wait_for(lambda l: l.startswith("bestmove "), 120)
        res["go_sec"] = round(time.time() - t_go, 2)
        if not ok:
            res["error"] = "no bestmove"
            res["stderr_tail"] = err_lines[-30:]
            res["stdout_tail"] = lines[-20:]
            return res
        res["ok"] = True
        res["bestmove_line"] = lines[-1]
        infos = [l for l in lines if l.startswith("info ")]
        score_infos = [l for l in infos if " nodes " in l and " score " in l]
        if score_infos:
            res["last_info"] = score_infos[-1]
            m = re.search(r"nodes\s+(\d+)", score_infos[-1])
            if m:
                res["nodes"] = int(m.group(1))
            md = re.search(r"depth\s+(\d+)", score_infos[-1])
            if md:
                res["depth"] = int(md.group(1))
        res["total_sec"] = round(time.time() - t0, 2)
    except Exception as e:
        res["error"] = f"exception: {e}"
    finally:
        try:
            send("quit")
        except Exception:
            pass
        try:
            p.wait(timeout=5)
        except Exception:
            p.kill()
        res["stderr_tail"] = err_lines[-30:]
    return res


def download_sf19(work: Path, detected: dict) -> tuple[Path, Path]:
    sf_tar = work / "sf19_linux.tar.gz"
    download(SF_URL, sf_tar, max_time=900)
    sha = sha256_file(sf_tar)
    detected["sf_tar_sha256"] = sha
    if sha != SF_SHA256:
        raise RuntimeError(f"SF sha mismatch: {sha}")
    sf_dir = work / "sf19"
    if sf_dir.exists():
        shutil.rmtree(sf_dir)
    sf_dir.mkdir(parents=True)
    run(["tar", "-xzf", str(sf_tar), "-C", str(sf_dir)], timeout=300, check=True)
    cands = list(sf_dir.glob("stockfish/stockfish-linux-x86-64-universal"))
    if not cands:
        raise RuntimeError(f"SF binary not found in {list(sf_dir.rglob('*'))[:30]}")
    sf_root = work / "sf"
    sf_root.mkdir(parents=True, exist_ok=True)
    sf_bin = sf_root / "stockfish"
    shutil.copy2(cands[0], sf_bin)
    sf_bin.chmod(sf_bin.stat().st_mode | stat.S_IEXEC)
    nnue_path = sf_root / "nn-1a298aa575a0.nnue"
    download(NNUE_URL, nnue_path, max_time=900)
    nnue_sha = sha256_file(nnue_path)
    detected["nnue_sha256"] = nnue_sha
    if nnue_sha != NNUE_SHA256:
        raise RuntimeError(f"NNUE sha mismatch: {nnue_sha}")
    p = subprocess.Popen(
        [str(sf_bin)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True,
    )
    p.stdin.write("uci\nsetoption name Threads value 2\nsetoption name Hash value 256\nsetoption name UCI_ShowWDL value true\nisready\ngo depth 8\nquit\n")
    p.stdin.flush()
    out, err = p.communicate(timeout=60)
    detected["sf_uciok"] = "uciok" in out and "bestmove " in out
    detected["sf_stderr_tail"] = (err or "")[-500:]
    detected["sf_nnue_info"] = [l for l in out.splitlines() if "NNUE" in l][:5]
    print("SF_CHECK", detected["sf_uciok"], detected["sf_nnue_info"], flush=True)
    if not detected["sf_uciok"]:
        raise RuntimeError(f"SF check failed: err={err[-500:]}")
    return sf_bin, nnue_path


def find_input_shard(patterns: list[str]) -> Path | None:
    for pat in patterns:
        hits = sorted(INPUT_ROOT.rglob(pat))
        if hits:
            return hits[0]
    return None


def normalize_input_path(src: Path, work: Path) -> Path:
    with src.open("rb") as f:
        magic = f.read(2)
    is_gz = magic == b"\x1f\x8b"
    if is_gz and not src.name.endswith(".gz"):
        dst = work / (src.name + ".gz")
    elif (not is_gz) and src.name.endswith(".gz"):
        dst = work / src.name[:-3]
    else:
        return src
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    return dst


def stats_summary(vals: list[int]) -> dict:
    if not vals:
        return {}
    s = sorted(vals)
    n = len(s)

    def q(p: float) -> int:
        return s[min(n - 1, int(n * p))]

    return {
        "n": n,
        "min": s[0],
        "p25": q(0.25),
        "median": s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2,
        "p75": q(0.75),
        "p90": q(0.90),
        "p99": q(0.99),
        "max": s[-1],
        "mean": round(sum(s) / n, 2),
    }


def analyze_output(out_path: Path, repo: Path, expected_records: int) -> dict:
    sys.path.insert(0, str(repo / "scripts"))
    from validate_candidate_record import validate_value  # type: ignore

    schema = json.loads((repo / "schemas" / "oracle_candidate_v1.json").read_text(encoding="utf-8"))
    n = 0
    schema_errs = 0
    first_schema_errs: list[str] = []
    lc0_fields = 0
    lc0_only = 0
    visits: list[int] = []
    depths: dict[str, int] = {}
    cp_non_null = 0
    wdl_non_null = 0
    mate_non_null = 0
    label_sources: dict[str, int] = {}
    first_lc0_info = None
    first_lc0_cand = None

    with gzip.open(out_path, "rt", encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            n += 1
            errs: list[str] = []
            validate_value(rec, schema, "$", errs)
            if errs:
                schema_errs += len(errs)
                if len(first_schema_errs) < 10:
                    first_schema_errs.append(f"line {lineno}: {errs[0]}")
            src = rec.get("label_source", "")
            label_sources[src] = label_sources.get(src, 0) + 1
            if first_lc0_info is None and rec.get("lc0_info") is not None:
                first_lc0_info = rec.get("lc0_info")
            for c in rec.get("candidates", []):
                if c.get("in_lc0"):
                    lc0_fields += 1
                    if not c.get("in_sf"):
                        lc0_only += 1
                    v = c.get("lc0_visits")
                    if isinstance(v, int):
                        visits.append(v)
                    d = c.get("lc0_depth")
                    if isinstance(d, int):
                        depths[str(d)] = depths.get(str(d), 0) + 1
                    if c.get("lc0_cp") is not None:
                        cp_non_null += 1
                    if c.get("lc0_wdl") is not None:
                        wdl_non_null += 1
                    if c.get("lc0_mate") is not None:
                        mate_non_null += 1
                    if first_lc0_cand is None:
                        first_lc0_cand = {k: c.get(k) for k in (
                            "move_uci", "in_sf", "in_lc0", "lc0_rank", "lc0_cp", "lc0_mate",
                            "lc0_wdl", "lc0_depth", "lc0_visits",
                        )}

    return {
        "records_out": n,
        "expected_records": expected_records,
        "schema_errors": schema_errs,
        "first_schema_errors": first_schema_errs,
        "label_sources": label_sources,
        "lc0_candidate_fields": lc0_fields,
        "lc0_only_candidates_added": lc0_only,
        "lc0_visits_stats": stats_summary(visits),
        "lc0_depth_hist": dict(sorted(depths.items(), key=lambda kv: int(kv[0]))),
        "lc0_cp_non_null": cp_non_null,
        "lc0_wdl_non_null": wdl_non_null,
        "lc0_mate_non_null": mate_non_null,
        "sample_lc0_info": first_lc0_info,
        "sample_lc0_cand": first_lc0_cand,
        "out_bytes": out_path.stat().st_size,
        "out_sha256": sha256_file(out_path),
    }


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)
    t_start = time.time()
    result: dict = {
        "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "pinned_lc0_commit": PINNED_COMMIT,
        "platform": platform.platform(),
        "cuda": detect_cuda(),
        "shards_requested": [s["name"] for s in SHARDS],
    }
    print("CUDA_INFO", json.dumps(result["cuda"], indent=2), flush=True)

    # 1. Clone maxxenchess repo & patch labeling scripts for Linux/Kaggle
    repo = WORK / "maxxenchess"
    if repo.exists():
        shutil.rmtree(repo)
    run(["git", "clone", "--depth", "1", "--branch", MAXXEN_REF, REPO_URL, str(repo)], timeout=600, check=True)
    result["maxxen_commit"] = run(["git", "-C", str(repo), "rev-parse", "HEAD"], timeout=30, check=True).stdout.strip()
    print("MAXXEN_COMMIT", result["maxxen_commit"], flush=True)
    patch_scripts(repo)

    # 2. Ensure python deps and build tools
    try:
        import chess  # noqa: F401
    except ImportError:
        run([sys.executable, "-m", "pip", "install", "-q", "chess"], timeout=300, check=True)
    for tool in ("git", "gcc", "g++", "ninja"):
        if not shutil.which(tool):
            raise RuntimeError(f"missing required tool: {tool}")
    if not shutil.which("meson"):
        run([sys.executable, "-m", "pip", "install", "-q", "meson", "ninja"], timeout=600, check=True)
    result["meson_version"] = run(["meson", "--version"], timeout=30).stdout.strip()
    result["ninja_version"] = run(["ninja", "--version"], timeout=30).stdout.strip()

    # 3. Build pinned Lc0 with CUDA + ONNX Runtime
    lc0_dir = WORK / "lc0"
    if not lc0_dir.exists():
        run(["git", "clone", "https://github.com/LeelaChessZero/lc0.git", str(lc0_dir)], timeout=600, check=True)
    run(["git", "-C", str(lc0_dir), "fetch", "--depth", "1", "origin", PINNED_COMMIT], timeout=300)
    run(["git", "-C", str(lc0_dir), "checkout", PINNED_COMMIT], timeout=120, check=True)
    result["lc0_checked_out"] = run(["git", "-C", str(lc0_dir), "rev-parse", "HEAD"], timeout=30).stdout.strip()
    if result["lc0_checked_out"] != PINNED_COMMIT:
        raise RuntimeError(f"Lc0 commit mismatch: {result['lc0_checked_out']}")

    cuda_major = result["cuda"].get("cuda_major")
    use_onnx = True
    ort_dir = None
    if cuda_major is not None and cuda_major < 12:
        use_onnx = False
    else:
        ort_url = ORT_URL_CUDA13 if (cuda_major is not None and cuda_major >= 13) else ORT_URL_CUDA12
        ort_tgz = WORK / "ort.tgz"
        print(f"Downloading ONNX Runtime: {ort_url}", flush=True)
        download(ort_url, ort_tgz, max_time=900)
        result["ort_tgz_sha256"] = sha256_file(ort_tgz)
        run(["tar", "-xzf", str(ort_tgz), "-C", str(WORK)], timeout=300, check=True)
        cands = sorted(WORK.glob("onnxruntime-linux-x64-gpu*"))
        if cands:
            ort_dir = cands[0]
        else:
            use_onnx = False

    build_dir = lc0_dir / "build" / "release"
    setup_attempts = []
    if result["cuda"].get("nvcc"):
        setup_attempts.append(
            ["meson", "setup", str(build_dir), "-Dbuildtype=release", "-Dcutlass=false", "-Dcudnn=false",
             "-Dispc=false", "-Dopenblas=false", "-Dblas=false", "-Dplain_cuda=true",
             "-Donnx=" + ("true" if use_onnx and ort_dir else "false")]
            + ([f"-Donnx_libdir={ort_dir / 'lib'}", f"-Donnx_include={ort_dir / 'include'}"] if use_onnx and ort_dir else [])
        )
    setup_attempts.append(
        ["meson", "setup", "--wipe", str(build_dir), "-Dbuildtype=release", "-Dcutlass=false", "-Dcudnn=false",
         "-Dispc=false", "-Dopenblas=false", "-Dblas=false", "-Dplain_cuda=false",
         "-Donnx=" + ("true" if use_onnx and ort_dir else "false")]
        + ([f"-Donnx_libdir={ort_dir / 'lib'}", f"-Donnx_include={ort_dir / 'include'}"] if use_onnx and ort_dir else [])
    )

    build_ok = False
    for i, cmd in enumerate(setup_attempts):
        print(f"Meson setup attempt {i+1}: {' '.join(cmd)}", flush=True)
        r = run(cmd, timeout=600, cwd=lc0_dir)
        print(r.stdout[-1200:], flush=True)
        print(r.stderr[-1200:], flush=True)
        if r.returncode != 0:
            continue
        t_b = time.time()
        r2 = run(["ninja", "-C", str(build_dir), "lc0"], timeout=1800, cwd=lc0_dir)
        result["lc0_build_sec"] = round(time.time() - t_b, 1)
        print(r2.stdout[-1500:], flush=True)
        print(r2.stderr[-1000:], flush=True)
        if r2.returncode == 0 and (build_dir / "lc0").is_file():
            build_ok = True
            result["build_config"] = cmd
            break
    result["build_ok"] = build_ok
    if not build_ok:
        raise RuntimeError("Lc0 CUDA/ONNX build failed")
    lc0_bin = build_dir / "lc0"
    result["lc0_bin_path"] = str(lc0_bin)
    result["lc0_bin_size"] = lc0_bin.stat().st_size
    result["lc0_bin_sha256"] = sha256_file(lc0_bin)

    # 4. Download and verify BT4 net
    bt4_path = WORK / "BT4-1024x15x32h-swa-6147500-policytune-332.pb.gz"
    if not bt4_path.is_file() or bt4_path.stat().st_size != BT4_SIZE:
        print("Downloading BT4-it332 net (382.6 MB)...", flush=True)
        t0 = time.time()
        download(BT4_URL, bt4_path, max_time=1800)
        result["bt4_download_sec"] = round(time.time() - t0, 1)
    result["bt4_path"] = str(bt4_path)
    result["bt4_size"] = bt4_path.stat().st_size
    result["bt4_sha256"] = sha256_file(bt4_path)
    if result["bt4_sha256"] != BT4_SHA256 or result["bt4_size"] != BT4_SIZE:
        raise RuntimeError(f"BT4 net mismatch: size={result['bt4_size']} sha={result['bt4_sha256']}")
    t0 = time.time()
    with gzip.open(bt4_path, "rb") as g:
        while g.read(8 * 1024 * 1024):
            pass
    result["bt4_gzip_ok"] = True
    result["bt4_gzip_check_sec"] = round(time.time() - t0, 1)
    print("BT4_NET_VERIFIED", result["bt4_size"], result["bt4_sha256"], flush=True)

    # 5. Download and verify Stockfish 19 Linux + NNUE
    sf_detect: dict = {}
    sf_bin, _nnue_path = download_sf19(WORK, sf_detect)
    result["sf_detect"] = sf_detect
    result["sf_bin"] = str(sf_bin)

    # 6. Environment & Lc0 preflight (prefer cuda-fp16)
    env = os.environ.copy()
    ld_paths = ["/usr/local/cuda/lib64", "/usr/local/cuda/lib64/stubs"]
    if ort_dir:
        ld_paths.insert(0, str(ort_dir / "lib"))
    env["LD_LIBRARY_PATH"] = ":".join(ld_paths + [env.get("LD_LIBRARY_PATH", "")])
    env["PATH"] = "/usr/local/cuda/bin:" + env.get("PATH", "")
    env["MAXXEN_HOME"] = str(repo)
    env["MAXXEN_SF_EXE"] = str(sf_bin)
    env["MAXXEN_SYZYGY_DIR"] = ""

    backends = []
    if result["cuda"].get("nvcc"):
        backends.extend(["cuda-fp16", "cuda"])
    if use_onnx and ort_dir:
        backends.append("onnx-cuda")
    result["preflight"] = []
    working_backend = None
    for be in backends:
        print(f"Preflight Lc0 backend={be} with BT4 (movetime 1500)...", flush=True)
        r = run_lc0_backend(lc0_bin, be, bt4_path, env, movetime_ms=1500)
        result["preflight"].append(r)
        print("PREFLIGHT_RESULT", json.dumps(r, indent=2), flush=True)
        if r.get("ok"):
            working_backend = be
            break
    if not working_backend:
        raise RuntimeError("No Lc0 backend passed preflight")
    result["working_backend"] = working_backend
    print(f"WORKING_BACKEND={working_backend}", flush=True)

    # 6b. Probe whether multiple GPUs are exposed and whether Lc0 can pin to GPU 1
    gpu_count = int(result["cuda"].get("gpu_count", 0) or 0)
    result["gpu_device_pinning_probe"] = []
    if gpu_count >= 2:
        print(f"MULTI_GPU_DETECTED count={gpu_count}; probing CUDA_VISIBLE_DEVICES 0/1 with Lc0", flush=True)
        for dev in ("0", "1"):
            env_dev = env.copy()
            env_dev["CUDA_VISIBLE_DEVICES"] = dev
            r = run_lc0_backend(lc0_bin, working_backend, bt4_path, env_dev, movetime_ms=500)
            entry = {
                "cuda_visible_devices": dev,
                "ok": r.get("ok"),
                "bestmove_line": r.get("bestmove_line"),
                "nodes": r.get("nodes"),
                "depth": r.get("depth"),
                "gpu_lines": [l for l in (r.get("stderr_tail") or []) if "GPU:" in l or "CUDA" in l][:8],
                "error": r.get("error"),
            }
            result["gpu_device_pinning_probe"].append(entry)
            print("PINNING_PROBE", json.dumps(entry), flush=True)
    else:
        result["gpu_device_pinning_probe"] = [{"skipped": True, "reason": f"gpu_count={gpu_count} (<2)"}]
        print(f"SINGLE_GPU_OR_UNKNOWN count={gpu_count}", flush=True)

    # 7. Locate and verify input shards
    mounted = sorted(str(p) for p in INPUT_ROOT.rglob("*") if p.is_file()) if INPUT_ROOT.is_dir() else []
    result["kaggle_input_files"] = mounted[:60]
    print("KAGGLE_INPUT_FILES", result["kaggle_input_files"], flush=True)

    resolved_inputs: dict[str, Path] = {}
    for sh in SHARDS:
        src = find_input_shard(sh["patterns"])
        if src is None:
            print(f"Input shard NOT FOUND: {sh['name']} patterns={sh['patterns']}", flush=True)
            continue
        sha = sha256_file(src)
        if sha not in (sh["expected_gz_sha256"], sh["expected_plain_sha256"]):
            raise RuntimeError(f"input shard sha mismatch {src}: {sha}")
        norm = normalize_input_path(src, WORK)
        resolved_inputs[sh["name"]] = norm
        print(f"INPUT_OK {sh['name']} src={src} norm={norm} sha256={sha}", flush=True)
    result["resolved_inputs"] = {k: str(v) for k, v in resolved_inputs.items()}
    if "m6round03_4000" not in resolved_inputs:
        raise RuntimeError("Required shard oracle_q_m6round03_4000_sf12_p16 not found in /kaggle/input")
    for sh in SHARDS:
        if sh["expected_gz_sha256"].startswith("FILL_"):
            raise RuntimeError(f"Expected SHA placeholders not filled for {sh['name']}")

    # 8. Run deep BT4 labeling phases sequentially (single Lc0 GPU context)
    result["shards"] = {}
    for sh in SHARDS:
        name = sh["name"]
        if name not in resolved_inputs:
            result["shards"][name] = {"skipped": True, "reason": "input shard not found"}
            continue
        elapsed = time.time() - t_start
        if name != SHARDS[0]["name"] and elapsed > 10800:
            result["shards"][name] = {"skipped": True, "reason": f"time_limit elapsed={elapsed:.1f}s"}
            print(f"Skipping {name}: elapsed={elapsed:.1f}s", flush=True)
            continue

        in_path = resolved_inputs[name]
        out_path = OUT_DIR / sh["out_name"]
        cmd = [
            sys.executable, str(repo / "scripts" / "label_lc0.py"),
            "--in", str(in_path),
            "--out", str(out_path),
            "--workers", "1",
            "--probe-depth", str(sh["probe_depth"]),
            "--syzygy-dir", "",
            "--sf-exe", str(sf_bin),
            "--sf-threads", "2",
            "--sf-hash", "256",
            "--lc0-exe", str(lc0_bin),
            "--lc0-args=" + f"--backend={working_backend}",
            "--lc0-weights", str(bt4_path),
            "--lc0-threads", "2",
            "--lc0-minibatch", "16",
            "--lc0-multipv", "3",
            "--lc0-movetime-ms", "1000",
        ]
        print(f"=== LABEL_START {name}: {' '.join(cmd)}", flush=True)
        t_s = time.time()
        r = subprocess.run(cmd, env=env, timeout=sh["timeout_sec"])
        dt = round(time.time() - t_s, 1)
        print(f"=== LABEL_DONE {name} rc={r.returncode} elapsed={dt}s", flush=True)
        if r.returncode != 0 or not out_path.is_file():
            raise RuntimeError(f"label_lc0 failed for {name}: rc={r.returncode}")
        stats = analyze_output(out_path, repo, sh["expected_records"])
        stats["elapsed_sec"] = dt
        stats["lc0_args"] = f"--backend={working_backend}"
        stats["lc0_threads"] = 2
        stats["lc0_minibatch"] = 16
        stats["lc0_multipv"] = 3
        stats["lc0_movetime_ms"] = 1000
        stats["workers"] = 1
        stats["sf_threads"] = 2
        stats["sf_hash"] = 256
        stats["probe_depth"] = sh["probe_depth"]
        result["shards"][name] = stats
        print("SHARD_STATS", json.dumps(stats, indent=2), flush=True)
        if stats["schema_errors"] > 0:
            raise RuntimeError(f"Schema validation failed for {name}: {stats['schema_errors']} errors")

    result["success"] = all(
        not v.get("skipped") and not v.get("schema_errors") and v.get("records_out", 0) > 0
        for v in result["shards"].values()
    )
    result["total_elapsed_sec"] = round(time.time() - t_start, 1)
    result["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    RESULT_PATH.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print("DEEP3_BT4_LABEL_SUCCESS" if result["success"] else "DEEP3_BT4_LABEL_INCOMPLETE", flush=True)
    return 0 if result["success"] else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        err = {
            "success": False,
            "error": repr(exc),
            "finished_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        try:
            RESULT_PATH.parent.mkdir(parents=True, exist_ok=True)
            RESULT_PATH.write_text(json.dumps(err, indent=2), encoding="utf-8")
        except Exception:
            pass
        print("DEEP3_BT4_LABEL_FAILED", repr(exc), flush=True)
        raise
