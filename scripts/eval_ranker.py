#!/usr/bin/env python3
"""Evaluate MaxxenRanker against SF top-1 and Level-2 heuristic arbiters on held-out data.

Simulates C++ fusion (base scores, safety gates, ranker blending, confidence fallback)
using the shared feature definitions in ranker_features.py.
"""
from __future__ import annotations

import argparse
import gzip
import json
import sys
from pathlib import Path

HOME = Path(r"D:\MAXXENCHESS")
SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(HOME / "tools" / "pylibs"))
sys.path.insert(0, str(SCRIPT_DIR))

import chess  # noqa: E402
import numpy as np  # noqa: E402

from ranker_features import (  # noqa: E402
    derive_position_class,
    is_syzygy_override,
    level2_scores,
    load_ranker,
    ranker_predict,
    record_features,
    softmax,
)


def open_jsonl(path: Path):
    if str(path).endswith(".gz"):
        return gzip.open(path, "rt", encoding="utf-8")
    return path.open("r", encoding="utf-8")


def evaluate_records(model: dict, records: list[dict], blend_weight: float, threshold: float,
                     verbose_samples: int = 0):
    n = len(records)
    if n == 0:
        return {"count": 0}
    reg_sf = 0.0
    reg_l2 = 0.0
    reg_rank = 0.0
    reg_blend = 0.0
    opt_sf = opt_l2 = opt_rank = opt_blend = 0
    reg_l2_by_phase = {"opening": 0.0, "middlegame": 0.0, "endgame": 0.0, "tactical": 0.0}
    reg_rank_by_phase = {"opening": 0.0, "middlegame": 0.0, "endgame": 0.0, "tactical": 0.0}
    cnt_by_phase = {"opening": 0, "middlegame": 0, "endgame": 0, "tactical": 0}
    better = equal = worse = 0
    blend_used = 0
    overturns = []

    for rec in records:
        X = record_features(rec, model["version"])
        logits, probs = ranker_predict(model, X)
        cands = rec["candidates"]
        target = np.array([float(c["oracle_expected"]) for c in cands], dtype=np.float64)
        best_exp = float(np.max(target))

        sf_idx = 0
        for i, c in enumerate(cands):
            if c.get("in_sf", True) and c.get("sf_rank") == 1:
                sf_idx = i
                break
        r_sf = best_exp - float(target[sf_idx])
        reg_sf += r_sf
        if abs(float(target[sf_idx]) - best_exp) < 1e-6:
            opt_sf += 1

        board = chess.Board(rec["fen"])
        pos_class = derive_position_class(board, cands)
        base, gate = level2_scores(rec, board, pos_class)
        l2_idx = int(np.argmax(base - gate))
        r_l2 = best_exp - float(target[l2_idx])
        reg_l2 += r_l2
        if abs(float(target[l2_idx]) - best_exp) < 1e-6:
            opt_l2 += 1

        rank_idx = int(np.argmax(logits))
        r_rank = best_exp - float(target[rank_idx])
        reg_rank += r_rank
        if abs(float(target[rank_idx]) - best_exp) < 1e-6:
            opt_rank += 1

        max_prob = float(np.max(probs))
        if (not is_syzygy_override(rec, board)) and blend_weight > 0.0 and max_prob >= threshold:
            sig = 1.0 / (1.0 + np.exp(-logits))
            fused = (1.0 - blend_weight) * base + blend_weight * sig - gate
            blend_used += 1
        else:
            fused = base - gate
        b_idx = int(np.argmax(fused))
        r_blend = best_exp - float(target[b_idx])
        reg_blend += r_blend
        if abs(float(target[b_idx]) - best_exp) < 1e-6:
            opt_blend += 1

        if r_rank < r_l2 - 1e-9:
            better += 1
        elif r_rank > r_l2 + 1e-9:
            worse += 1
        else:
            equal += 1
        cnt_by_phase[pos_class] += 1
        reg_l2_by_phase[pos_class] += r_l2
        reg_rank_by_phase[pos_class] += r_rank
        if (r_rank < r_l2 - 1e-9 or r_blend < r_l2 - 1e-9) and len(overturns) < verbose_samples:
            overturns.append({
                "position_id": rec["position_id"],
                "fen": rec["fen"],
                "phase": pos_class,
                "sf_move": cands[sf_idx]["move_uci"],
                "l2_move": cands[l2_idx]["move_uci"],
                "ranker_move": cands[rank_idx]["move_uci"],
                "blended_move": cands[b_idx]["move_uci"],
                "oracle_best": rec["oracle_best_move"],
                "regret_l2": round(r_l2, 6),
                "regret_ranker": round(r_rank, 6),
                "regret_blended": round(r_blend, 6),
                "ranker_max_prob": round(max_prob, 4),
            })

    per_phase = {}
    for pk, cnt in cnt_by_phase.items():
        if cnt:
            per_phase[pk] = {
                "count": cnt,
                "mean_regret_level2": round(reg_l2_by_phase[pk] / cnt, 6),
                "mean_regret_ranker": round(reg_rank_by_phase[pk] / cnt, 6),
            }
    out = {
        "count": n,
        "feature_version": model["version"],
        "feature_dim": model["input_dim"],
        "blend_weight": blend_weight,
        "threshold": threshold,
        "mean_regret_sf_top1": round(reg_sf / n, 6),
        "mean_regret_level2": round(reg_l2 / n, 6),
        "mean_regret_ranker": round(reg_rank / n, 6),
        "mean_regret_rank_blended": round(reg_blend / n, 6),
        "optimal_tie_acc": {
            "sf_top1": round(opt_sf / n, 4),
            "level2": round(opt_l2 / n, 4),
            "ranker": round(opt_rank / n, 4),
            "ranker_blended": round(opt_blend / n, 4),
        },
        "vs_level2_better_equal_worse": [better, equal, worse],
        "blend_used_count": blend_used,
        "per_phase": per_phase,
    }
    if verbose_samples > 0:
        out["overturn_samples"] = overturns
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", nargs="+", required=True)
    ap.add_argument("--model", default=str(HOME / "models" / "maxxen1.0.0.ranker"))
    ap.add_argument("--split", default="test", choices=["train", "val", "test", "all"])
    ap.add_argument("--blend-weight", type=float, default=0.25)
    ap.add_argument("--threshold", type=float, default=0.25)
    ap.add_argument("--out-json", default="")
    ap.add_argument("--samples", type=int, default=0)
    args = ap.parse_args()

    model = load_ranker(Path(args.model))
    records = []
    for p in args.data:
        with open_jsonl(Path(p)) as f:
            for line in f:
                line = line.strip()
                if line:
                    records.append(json.loads(line))
    if args.split != "all":
        records = [r for r in records if r.get("split") == args.split]

    report = evaluate_records(model, records, args.blend_weight, args.threshold, args.samples)
    print(json.dumps(report, indent=2), flush=True)
    if args.out_json:
        Path(args.out_json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out_json).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    if report.get("count", 0) == 0:
        print("VERDICT: FAIL -- no records in split")
        return 1
    beats = report["mean_regret_ranker"] < report["mean_regret_level2"] - 1e-9
    no_blend_regress = report["mean_regret_rank_blended"] <= report["mean_regret_level2"] + 1e-9
    if beats and no_blend_regress:
        print("VERDICT: PASS")
        return 0
    print(
        "VERDICT: FAIL -- "
        f"ranker regret {report['mean_regret_ranker']} vs level2 {report['mean_regret_level2']}, "
        f"blended {report['mean_regret_rank_blended']}"
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
