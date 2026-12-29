#!/usr/bin/env python3
"""Reusable Kaggle CPU SPRT runner for MAXXEN 1.0.0.

Stages a version of frmaxxen/maxxen-sprt by injecting a job spec into a copy of
kaggle/maxxen_sprt/m5_sprt.py, pushes/runs via scripts/kaggle_run_kernel.py,
downloads outputs into stage/m5_sprt/, and optionally archives key artifacts to
H: MAXXENCHESS lake via scripts/lake_sync.py.
"""
from __future__ import annotations

import argparse
import ast
import json
import pprint
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KERNEL_SRC = ROOT / "kaggle" / "maxxen_sprt"
RUN_KERNEL = ROOT / "scripts" / "kaggle_run_kernel.py"
LAKE_SYNC = ROOT / "scripts" / "lake_sync.py"


def inject_job_spec(template: str, spec: dict) -> str:
    pattern = re.compile(r"# --- BEGIN JOB_SPEC ---.*?# --- END JOB_SPEC ---", re.DOTALL)
    replacement = (
        "# --- BEGIN JOB_SPEC ---\n"
        f"JOB_SPEC = {pprint.pformat(spec, width=100, sort_dicts=False)}\n"
        "# --- END JOB_SPEC ---"
    )
    out, n = pattern.subn(lambda _: replacement, template)
    if n != 1:
        raise RuntimeError(f"expected 1 JOB_SPEC block in template, found {n}")
    return out


def stage_kernel(spec: dict, staging_dir: Path) -> None:
    if staging_dir.exists():
        shutil.rmtree(staging_dir)
    staging_dir.mkdir(parents=True, exist_ok=True)
    meta = json.loads((KERNEL_SRC / "kernel-metadata.json").read_text(encoding="utf-8"))
    (staging_dir / "kernel-metadata.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    template = (KERNEL_SRC / "m5_sprt.py").read_text(encoding="utf-8")
    code = inject_job_spec(template, spec)
    (staging_dir / meta["code_file"]).write_text(code, encoding="utf-8")
    (staging_dir / "job_spec.json").write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8")


def archive_outputs(out_dir: Path, run_id: str, extra_tag: str | None = None,
                    manifest_prefix: str = "sprt-m5", rel_prefix: str = "sprt/m5") -> dict:
    """Archive downloaded Kaggle outputs into H: MAXXENCHESS/<rel_prefix>/ via lake_sync.py."""
    result_path = out_dir / "m5_sprt_result.json"
    result_name = "m5_sprt_result.json"
    if not result_path.is_file() and (out_dir / "gpu_sprt_result.json").is_file():
        result_path = out_dir / "gpu_sprt_result.json"
        result_name = "gpu_sprt_result.json"
    if not result_path.is_file():
        raise RuntimeError(f"missing m5_sprt_result.json/gpu_sprt_result.json in {out_dir}")
    result = json.loads(result_path.read_text(encoding="utf-8"))
    archived = []
    total_games = sum(int(j.get("report", {}).get("pgn_games", 0)) for j in result.get("jobs", []))
    for top_name, rel_dst, ds_suffix, rc in [
        (result_name, f"{rel_prefix}/{run_id}_result.json", "result", total_games),
        ("kaggle_logs.txt", f"{rel_prefix}/{run_id}_kaggle_logs.txt", "kaggle-log", total_games),
    ]:
        src = out_dir / top_name
        if src.is_file():
            ds_id = f"{manifest_prefix}-{extra_tag or run_id}-{ds_suffix}"
            cmd = [
                sys.executable, str(LAKE_SYNC),
                "--src", str(src),
                "--relative-dst", rel_dst,
                "--dataset-id", ds_id,
                "--tier", "sprt",
                "--schema-version", "1",
                "--record-count", str(rc),
            ]
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
            print(r.stdout.strip(), flush=True)
            if r.returncode != 0:
                print(f"ARCHIVE_ERR {src}: {r.stderr}", flush=True)
                raise RuntimeError(f"lake_sync failed for {src}")
            manifest = Path(r"H:\MAXXENCHESS\manifests") / f"{ds_id}.json"
            v = subprocess.run(
                [sys.executable, str(LAKE_SYNC), "--verify-manifest", str(manifest)],
                capture_output=True, text=True, timeout=300,
            )
            print(v.stdout.strip(), flush=True)
            if v.returncode != 0:
                raise RuntimeError(f"verify-manifest failed for {manifest}")
            archived.append({"src": str(src), "dst": rel_dst, "manifest": str(manifest), "record_count": rc})
    for job in result.get("jobs", []):
        name = job["name"]
        games = int(job.get("report", {}).get("pgn_games", 0))
        tag = extra_tag or run_id
        candidates = [
            (out_dir / f"{name}.pgn", f"{rel_prefix}/{name}.pgn", f"{manifest_prefix}-{tag}-{name}-pgn", games),
            (out_dir / f"{name}_report.json", f"{rel_prefix}/{name}_report.json", f"{manifest_prefix}-{tag}-{name}-report", games),
            (out_dir / f"{name}_cutechess.log", f"{rel_prefix}/{name}_cutechess.log", f"{manifest_prefix}-{tag}-{name}-cutechess-log", games),
        ]
        # Include any gzipped disagreement logs at top level.
        for gz in sorted(out_dir.glob(f"{name}_*.jsonl.gz")):
            gz_rows = games
            try:
                import gzip as _gzip
                with _gzip.open(gz, "rt", encoding="utf-8", errors="replace") as _gf:
                    gz_rows = sum(1 for _ln in _gf if _ln.strip())
            except Exception:
                pass
            candidates.append((gz, f"{rel_prefix}/{gz.name}", f"{manifest_prefix}-{tag}-{gz.stem.replace('.', '-')}", gz_rows))
        for src, rel_dst, ds_id, rc in candidates:
            if not src.is_file():
                continue
            cmd = [
                sys.executable, str(LAKE_SYNC),
                "--src", str(src),
                "--relative-dst", rel_dst,
                "--dataset-id", ds_id,
                "--tier", "sprt",
                "--schema-version", "1",
                "--record-count", str(rc),
            ]
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
            print(r.stdout.strip(), flush=True)
            if r.returncode != 0:
                print(f"ARCHIVE_ERR {src}: {r.stderr}", flush=True)
                raise RuntimeError(f"lake_sync failed for {src}")
            manifest = Path(r"H:\MAXXENCHESS\manifests") / f"{ds_id}.json"
            v = subprocess.run(
                [sys.executable, str(LAKE_SYNC), "--verify-manifest", str(manifest)],
                capture_output=True, text=True, timeout=300,
            )
            print(v.stdout.strip(), flush=True)
            if v.returncode != 0:
                raise RuntimeError(f"verify-manifest failed for {manifest}")
            archived.append({"src": str(src), "dst": rel_dst, "manifest": str(manifest), "record_count": rc})
    summary = {
        "run_id": run_id,
        "result_path": str(result_path),
        "archived": archived,
    }
    (out_dir / "archive_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", type=Path, help="Path to JSON job spec")
    ap.add_argument("--staging-dir", type=Path, default=ROOT / "stage" / "m5_sprt" / "kernel_staging")
    ap.add_argument("--out-dir", type=Path, help="Download output directory")
    ap.add_argument("--ref", default="frmaxxen/maxxen-sprt")
    ap.add_argument("--interval", type=int, default=15)
    ap.add_argument("--max-minutes", type=float, default=18.0)
    ap.add_argument("--stage-only", action="store_true", help="Only stage kernel folder, do not push")
    ap.add_argument("--archive-only", action="store_true", help="Only archive existing --out-dir to H: lake")
    ap.add_argument("--no-push", action="store_true")
    ap.add_argument("--archive", action="store_true", help="Archive outputs to H: lake after download")
    ap.add_argument("--archive-tag", default=None)
    ap.add_argument("--manifest-prefix", default="sprt-m5", help="H: manifest dataset-id prefix (default sprt-m5)")
    ap.add_argument("--rel-prefix", default="sprt/m5", help="H: relative destination folder (default sprt/m5)")
    args = ap.parse_args()

    if args.archive_only:
        if not args.out_dir:
            raise RuntimeError("--archive-only requires --out-dir")
        res_path = args.out_dir / "m5_sprt_result.json"
        if not res_path.is_file() and (args.out_dir / "gpu_sprt_result.json").is_file():
            res_path = args.out_dir / "gpu_sprt_result.json"
        result = json.loads(res_path.read_text(encoding="utf-8"))
        run_id = result.get("run_id", args.out_dir.name)
        summary = archive_outputs(args.out_dir, run_id, args.archive_tag, args.manifest_prefix, args.rel_prefix)
        print("ARCHIVE_DONE", json.dumps(summary, indent=2), flush=True)
        return 0

    if args.spec:
        spec = json.loads(args.spec.read_text(encoding="utf-8"))
    else:
        # Extract default JOB_SPEC from m5_sprt.py.
        src = (KERNEL_SRC / "m5_sprt.py").read_text(encoding="utf-8")
        m = re.search(r"# --- BEGIN JOB_SPEC ---\s*JOB_SPEC\s*=\s*(\{.*?\})\s*# --- END JOB_SPEC ---", src, re.DOTALL)
        if not m:
            raise RuntimeError("cannot parse default JOB_SPEC")
        spec = ast.literal_eval(m.group(1))

    run_id = spec.get("run_id", "m5_sprt")
    out_dir = args.out_dir or (ROOT / "stage" / "m5_sprt" / f"out_{run_id}")
    stage_kernel(spec, args.staging_dir)
    print(f"STAGED {args.staging_dir} run_id={run_id}", flush=True)
    if args.stage_only:
        return 0

    cmd = [
        sys.executable, str(RUN_KERNEL),
        "--kernel-dir", str(args.staging_dir),
        "--ref", args.ref,
        "--out-dir", str(out_dir),
        "--interval", str(args.interval),
        "--max-minutes", str(args.max_minutes),
    ]
    if args.no_push:
        cmd.append("--no-push")
    rc = subprocess.run(cmd).returncode
    if rc != 0:
        print(f"KAGGLE_RUN_FAILED rc={rc}", flush=True)
        return rc
    if args.archive:
        summary = archive_outputs(out_dir, run_id, args.archive_tag, args.manifest_prefix, args.rel_prefix)
        print("ARCHIVE_DONE", json.dumps(summary, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
