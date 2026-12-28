#!/usr/bin/env python3
"""Verify C++ RankerModel feature extraction matches Python ranker_features.py exactly."""
from __future__ import annotations

import argparse
import gzip
import json
import subprocess
import sys
from pathlib import Path

HOME = Path(r"D:\MAXXENCHESS")
SCRIPT_DIR = Path(r"D:\MAXXENCHESS\scripts")
sys.path.insert(0, str(HOME / "tools" / "pylibs"))
sys.path.insert(0, str(SCRIPT_DIR))

import chess  # noqa: E402
import numpy as np  # noqa: E402

from ranker_features import (  # noqa: E402
    derive_position_class,
    is_in_lc0,
    is_in_sf,
    load_ranker,
    ranker_predict,
    record_features,
)

CLI = HOME / "build" / "maxxen_ranker_cli.exe"


def open_jsonl(path: Path):
    if str(path).endswith(".gz"):
        return gzip.open(path, "rt", encoding="utf-8")
    return path.open("r", encoding="utf-8")


def fmt(v, default="NA"):
    if v is None:
        return default
    return f"{v:.8g}" if isinstance(v, float) else str(v)


def cand_to_tsv(c: dict) -> str:
    in_sf = 1 if is_in_sf(c) else 0
    in_lc0 = 1 if is_in_lc0(c) else 0
    sf_rank = int(c.get("sf_rank") or 0) if in_sf else 0
    sf_cp = c.get("sf_cp") if in_sf else None
    sf_mate = c.get("sf_mate") if in_sf else None
    sf_depth = c.get("sf_depth") if in_sf else None
    sf_wdl = c.get("sf_wdl") if in_sf else None
    pv_len = len(c.get("sf_pv") or []) if in_sf else 0
    lc0_rank = int(c.get("lc0_rank") or 0) if in_lc0 else 0
    lc0_cp = c.get("lc0_cp") if in_lc0 else None
    lc0_mate = c.get("lc0_mate") if in_lc0 else None
    lc0_wdl = c.get("lc0_wdl") if in_lc0 else None
    lc0_visits = c.get("lc0_visits") if in_lc0 else None
    syz_wdl = c.get("syzygy_wdl")
    syz_dtz = c.get("syzygy_dtz")
    syz_has = 1 if syz_wdl is not None else 0
    lc0_top = 1 if (in_lc0 and lc0_rank == 1) else 0
    sw, sd, sl = (sf_wdl[0], sf_wdl[1], sf_wdl[2]) if sf_wdl and len(sf_wdl) >= 3 else (None, None, None)
    lw, ld, ll = (lc0_wdl[0], lc0_wdl[1], lc0_wdl[2]) if lc0_wdl and len(lc0_wdl) >= 3 else (None, None, None)
    fields = [
        c["move_uci"],
        str(in_sf),
        str(sf_rank),
        fmt(sf_cp),
        fmt(sf_mate),
        fmt(sf_depth),
        fmt(sw),
        fmt(sd),
        fmt(sl),
        str(pv_len),
        str(in_lc0),
        str(lc0_rank),
        fmt(lc0_cp),
        fmt(lc0_mate),
        fmt(lw),
        fmt(ld),
        fmt(ll),
        fmt(lc0_visits),
        str(syz_has),
        str(int(syz_wdl) if syz_has else 0),
        str(int(syz_dtz) if (syz_has and syz_dtz is not None) else 0),
        str(lc0_top),
    ]
    return ",".join(fields)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=str(HOME / "models" / "maxxen1.0.0.ranker"))
    ap.add_argument("--data", nargs="+", required=True)
    ap.add_argument("--limit", type=int, default=40)
    args = ap.parse_args()

    model_path = str(Path(args.model).resolve())
    model = load_ranker(Path(args.model))
    records = []
    for p in args.data:
        with open_jsonl(Path(p)) as f:
            for line in f:
                line = line.strip()
                if line:
                    records.append(json.loads(line))
    # Prefer records with Lc0 features if present, then fill with others.
    records.sort(key=lambda r: (0 if any(is_in_lc0(c) for c in r["candidates"]) else 1))
    records = records[: args.limit]
    assert records, "no records"

    lines = []
    py_logits = []
    for rec in records:
        board = chess.Board(rec["fen"])
        pos_class = derive_position_class(board, rec["candidates"])
        X = record_features(rec, model["version"])
        logits, _ = ranker_predict(model, X)
        py_logits.append(logits)
        cand_str = ";".join(cand_to_tsv(c) for c in rec["candidates"])
        lines.append(f"{model_path}\t{rec['fen']}\t{pos_class}\t{cand_str}")

    proc = subprocess.run(
        [str(CLI)],
        input="\n".join(lines) + "\n",
        capture_output=True,
        text=True,
        timeout=60,
    )
    if proc.returncode != 0:
        print("C++ CLI failed:", proc.returncode, proc.stderr)
        print("VERDICT: FAIL -- C++ parity CLI error")
        return 1
    out_lines = [l.strip() for l in proc.stdout.splitlines() if l.strip()]
    assert len(out_lines) == len(records), f"line count mismatch {len(out_lines)} vs {len(records)}"
    max_diff = 0.0
    total_diff = 0.0
    count = 0
    bad = 0
    for rec, py_log, out_line in zip(records, py_logits, out_lines):
        cpp_log = np.array([float(x) for x in out_line.split()], dtype=np.float64)
        if cpp_log.shape != py_log.shape:
            bad += 1
            print("shape mismatch", rec["position_id"], py_log.shape, cpp_log.shape)
            continue
        diff = float(np.max(np.abs(py_log - cpp_log)))
        max_diff = max(max_diff, diff)
        total_diff += float(np.sum(np.abs(py_log - cpp_log)))
        count += int(py_log.size)
        if diff > 1e-4:
            bad += 1
            if bad <= 3:
                print(f"MISMATCH {rec['position_id']} max_diff={diff:.6g}")
                print("  py :", py_log)
                print("  cpp:", cpp_log)
    print(
        f"parity_records={len(records)} candidates={count} max_abs_diff={max_diff:.3e} "
        f"mean_abs_diff={(total_diff / max(1, count)):.3e} mismatches={bad}"
    )
    if bad == 0 and max_diff < 1e-4:
        print("VERDICT: PASS")
        return 0
    print("VERDICT: FAIL -- feature parity mismatch")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
