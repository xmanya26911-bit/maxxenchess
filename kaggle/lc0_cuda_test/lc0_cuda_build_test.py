"""Kaggle GPU validation: build pinned Lc0 commit with CUDA/ONNX and test BT4-it332 net."""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

PINNED_COMMIT = "fbe586b620f4658bbfafb65fc707fb15320125ff"
BT4_URL = "https://huggingface.co/notune/lc0-nets-backup/resolve/main/BT4-1024x15x32h-swa-6147500-policytune-332.pb.gz"
BT4_SIZE = 382645315
BT4_SHA256 = "e6ada9d6c4a769bfab3aa0848d82caeb809aa45f83e6c605fc58a31d21bdd618"
ORT_URL_CUDA12 = "https://github.com/microsoft/onnxruntime/releases/download/v1.32.0/onnxruntime-linux-x64-gpu_cuda12-1.32.0.tgz"
ORT_URL_CUDA13 = "https://github.com/microsoft/onnxruntime/releases/download/v1.32.0/onnxruntime-linux-x64-gpu_cuda13-1.32.0.tgz"

OUT_DIR = Path(os.environ.get("MAXXEN_OUT_DIR", "/kaggle/working"))
WORK = Path(os.environ.get("MAXXEN_WORK_DIR", "/tmp/maxxen_kaggle"))
RESULT_PATH = OUT_DIR / "lc0_cuda_result.json"


def run(cmd, timeout=1200, env=None, check=False, cwd=None):
    t0 = time.time()
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env, cwd=cwd)
    dt = time.time() - t0
    if check and r.returncode != 0:
        raise RuntimeError(f"command failed rc={r.returncode} ({dt:.1f}s): {' '.join(cmd)}\nSTDOUT:\n{r.stdout[-2000:]}\nSTDERR:\n{r.stderr[-2000:]}")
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
        ["curl", "-L", "--fail", "--retry", "4", "--retry-delay", "3",
         "--connect-timeout", "30", "--max-time", str(max_time), "-sS", "-o", str(dest), url],
        capture_output=True, text=True,
    )
    if r.returncode != 0:
        raise RuntimeError(f"download failed {url}: rc={r.returncode} {r.stderr[:500]}")


def detect_cuda():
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
        r = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"],
                           capture_output=True, text=True, timeout=30)
        info["nvidia_smi_gpu"] = r.stdout.strip()
    except Exception as e:
        info["nvidia_smi_gpu"] = f"err: {e}"
    try:
        import torch
        info["torch"] = torch.__version__
        info["torch_cuda"] = torch.version.cuda
        info["torch_device"] = torch.cuda.get_device_name(0) if torch.cuda.is_available() else None
    except Exception as e:
        info["torch"] = f"unavailable: {e}"
    return info


def run_lc0_backend(lc0_bin: Path, backend: str, net_path: Path, env: dict) -> dict:
    cmd = [str(lc0_bin), f"--backend={backend}", f"--weights={net_path}"]
    res = {"backend": backend, "ok": False}
    t0 = time.time()
    try:
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             text=True, bufsize=1, env=env)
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
        res["uci_id_lines"] = [l for l in lines if l.startswith("id name") or l.startswith("option name Backend")][:5]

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
        send("go movetime 1500")
        ok, lines = wait_for(lambda l: l.startswith("bestmove "), 120)
        res["go_sec"] = round(time.time() - t_go, 2)
        if not ok:
            res["error"] = "no bestmove"
            res["stderr_tail"] = err_lines[-30:]
            res["stdout_tail"] = lines[-20:]
            return res
        res["ok"] = True
        best_line = lines[-1]
        res["bestmove_line"] = best_line
        parts = best_line.split()
        res["bestmove"] = parts[1] if len(parts) > 1 else ""
        infos = [l for l in lines if l.startswith("info ")]
        res["info_count"] = len(infos)
        res["last_info"] = infos[-1] if infos else ""
        score_infos = [l for l in infos if " nodes " in l and " score " in l]
        if score_infos:
            m = re.search(r"nodes\s+(\d+)", score_infos[-1])
            if m:
                res["nodes"] = int(m.group(1))
        res["total_sec"] = round(time.time() - t0, 2)
    except Exception as e:
        res["error"] = f"exception: {e}"
        res["stderr_tail"] = err_lines[-30:]
    finally:
        try:
            send("quit")
        except Exception:
            pass
        try:
            p.wait(timeout=5)
        except Exception:
            p.kill()
        res["stderr_tail"] = err_lines[-40:]
    return res


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)
    result = {"pinned_commit": PINNED_COMMIT, "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}

    result["cuda"] = detect_cuda()
    print("CUDA_INFO", json.dumps(result["cuda"], indent=2), flush=True)

    # Build tools
    for tool in ("git", "gcc", "g++", "ninja"):
        if not shutil.which(tool):
            raise RuntimeError(f"missing required tool: {tool}")
    if not shutil.which("meson"):
        run([sys.executable, "-m", "pip", "install", "-q", "meson", "ninja"], timeout=600, check=True)
    result["meson_version"] = run(["meson", "--version"], timeout=30).stdout.strip()
    result["ninja_version"] = run(["ninja", "--version"], timeout=30).stdout.strip()

    # Clone Lc0 at pinned commit
    lc0_dir = WORK / "lc0"
    if not lc0_dir.exists():
        run(["git", "clone", "https://github.com/LeelaChessZero/lc0.git", str(lc0_dir)], timeout=600, check=True)
    run(["git", "-C", str(lc0_dir), "fetch", "--depth", "1", "origin", PINNED_COMMIT], timeout=300)
    run(["git", "-C", str(lc0_dir), "checkout", PINNED_COMMIT], timeout=120, check=True)
    result["checked_out"] = run(["git", "-C", str(lc0_dir), "rev-parse", "HEAD"], timeout=30).stdout.strip()

    # ONNX Runtime GPU tarball
    cuda_major = result["cuda"].get("cuda_major")
    use_onnx = True
    ort_dir = None
    if cuda_major is not None and cuda_major < 12:
        use_onnx = False
        result["onnx_note"] = f"CUDA major {cuda_major} < 12; relying on native CUDA backend"
    else:
        ort_url = ORT_URL_CUDA13 if (cuda_major is not None and cuda_major >= 13) else ORT_URL_CUDA12
        ort_tgz = WORK / "ort.tgz"
        print(f"Downloading ONNX Runtime: {ort_url}", flush=True)
        t0 = time.time()
        download(ort_url, ort_tgz, max_time=900)
        run(["tar", "-xzf", str(ort_tgz), "-C", str(WORK)], timeout=300, check=True)
        candidates = sorted(WORK.glob("onnxruntime-linux-x64-gpu*"))
        if candidates:
            ort_dir = candidates[0]
        else:
            use_onnx = False
            result["onnx_note"] = "ORT tarball extracted but directory not found"
        result["ort_download_sec"] = round(time.time() - t0, 1)

    # Configure & build Lc0
    have_nvcc = bool(result["cuda"].get("nvcc"))
    build_dir = lc0_dir / "build" / "release"
    setup_attempts = []
    if have_nvcc:
        setup_attempts.append(["meson", "setup", str(build_dir), "-Dbuildtype=release", "-Dcutlass=false", "-Dcudnn=false",
                               "-Dispc=false", "-Dopenblas=false", "-Dblas=false", "-Dplain_cuda=true",
                               "-Donnx=" + ("true" if use_onnx and ort_dir else "false")]
                              + ([f"-Donnx_libdir={ort_dir / 'lib'}", f"-Donnx_include={ort_dir / 'include'}"] if use_onnx and ort_dir else []))
    setup_attempts.append(["meson", "setup", "--wipe", str(build_dir), "-Dbuildtype=release", "-Dcutlass=false", "-Dcudnn=false",
                           "-Dispc=false", "-Dopenblas=false", "-Dblas=false", "-Dplain_cuda=false",
                           "-Donnx=" + ("true" if use_onnx and ort_dir else "false")]
                          + ([f"-Donnx_libdir={ort_dir / 'lib'}", f"-Donnx_include={ort_dir / 'include'}"] if use_onnx and ort_dir else []))

    build_ok = False
    build_logs = []
    for i, cmd in enumerate(setup_attempts):
        print(f"Meson setup attempt {i+1}: {' '.join(cmd)}", flush=True)
        r = run(cmd, timeout=600, cwd=lc0_dir)
        build_logs.append({"stage": f"setup_{i+1}", "cmd": cmd, "rc": r.returncode, "stdout_tail": r.stdout[-2000:], "stderr_tail": r.stderr[-2000:]})
        print(r.stdout[-2000:], flush=True)
        print(r.stderr[-2000:], flush=True)
        if r.returncode != 0:
            continue
        r2 = run(["ninja", "-C", str(build_dir)], timeout=2400, cwd=lc0_dir)
        build_logs.append({"stage": f"build_{i+1}", "rc": r2.returncode, "stdout_tail": r2.stdout[-3000:], "stderr_tail": r2.stderr[-3000:]})
        print(r2.stdout[-2000:], flush=True)
        print(r2.stderr[-2000:], flush=True)
        if r2.returncode == 0 and (build_dir / "lc0").is_file():
            build_ok = True
            result["build_config"] = cmd
            break
    result["build_ok"] = build_ok
    result["build_logs"] = build_logs
    if not build_ok:
        result["success"] = False
        result["error"] = "Lc0 build failed"
        RESULT_PATH.write_text(json.dumps(result, indent=2), encoding="utf-8")
        print("LC0_CUDA_TEST_FAILED", flush=True)
        return

    lc0_bin = build_dir / "lc0"
    result["lc0_bin_size"] = lc0_bin.stat().st_size
    help_r = run([str(lc0_bin), "--help"], timeout=30)
    result["lc0_help_tail"] = ((help_r.stdout or "") + "\n" + (help_r.stderr or ""))[-2500:]

    # Download BT4-it332 net
    net_path = WORK / "BT4-1024x15x32h-swa-6147500-policytune-332.pb.gz"
    if not net_path.is_file() or net_path.stat().st_size != BT4_SIZE:
        print("Downloading BT4-it332 net (382.6 MB)...", flush=True)
        t0 = time.time()
        download(BT4_URL, net_path, max_time=1800)
        result["bt4_download_sec"] = round(time.time() - t0, 1)
    result["bt4_size"] = net_path.stat().st_size
    sha = sha256_file(net_path)
    result["bt4_sha256"] = sha
    if sha != BT4_SHA256:
        result["success"] = False
        result["error"] = f"BT4 sha256 mismatch: {sha}"
        RESULT_PATH.write_text(json.dumps(result, indent=2), encoding="utf-8")
        print("LC0_CUDA_TEST_FAILED", flush=True)
        return
    # gzip CRC check
    t0 = time.time()
    with gzip.open(net_path, "rb") as g:
        while g.read(8 * 1024 * 1024):
            pass
    result["bt4_gzip_ok"] = True
    result["bt4_gzip_check_sec"] = round(time.time() - t0, 1)

    env = os.environ.copy()
    ld_paths = ["/usr/local/cuda/lib64", "/usr/local/cuda/lib64/stubs"]
    if ort_dir:
        ld_paths.insert(0, str(ort_dir / "lib"))
    env["LD_LIBRARY_PATH"] = ":".join(ld_paths + [env.get("LD_LIBRARY_PATH", "")])
    env["PATH"] = "/usr/local/cuda/bin:" + env.get("PATH", "")

    backends = []
    if use_onnx and ort_dir:
        backends.append("onnx-cuda")
    if have_nvcc:
        backends.extend(["cuda-fp16", "cuda"])
    result["backend_attempts"] = []
    for be in backends:
        print(f"Testing Lc0 backend {be} with BT4-it332...", flush=True)
        r = run_lc0_backend(lc0_bin, be, net_path, env)
        result["backend_attempts"].append(r)
        print("BACKEND_RESULT", json.dumps(r, indent=2), flush=True)
        if r.get("ok"):
            result["success"] = True
            result["working_backend"] = be
            break
    if "success" not in result:
        result["success"] = False
        result["error"] = "no backend succeeded"

    result["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    RESULT_PATH.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print("LC0_CUDA_TEST_SUCCESS" if result.get("success") else "LC0_CUDA_TEST_FAILED", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        err = {"success": False, "unhandled_exception": repr(exc)}
        try:
            RESULT_PATH.parent.mkdir(parents=True, exist_ok=True)
            RESULT_PATH.write_text(json.dumps(err, indent=2), encoding="utf-8")
        except Exception:
            pass
        print("LC0_CUDA_TEST_FAILED", repr(exc), flush=True)
        raise
