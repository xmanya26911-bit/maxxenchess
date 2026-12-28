#!/usr/bin/env python3
"""Train the MAXXEN 1.0.0 candidate-ranking model (Level 3) from OracleCandidate v1 shards.

Model: shared listwise MLP over engineered candidate features (numpy implementation),
trained with Adam on soft oracle_expected distributions. Exports a compact text weight
file (`maxxen1.0.0.ranker`, MAXXENRANKER 1|2) for fast CPU inference in C++.
"""
from __future__ import annotations

import argparse
import gzip
import json
import math
import sys
import time
from pathlib import Path

HOME = Path(r"D:\MAXXENCHESS")
SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(HOME / "tools" / "pylibs"))
sys.path.insert(0, str(SCRIPT_DIR))

import chess  # noqa: E402
import numpy as np  # noqa: E402

from ranker_features import (  # noqa: E402
    FEATURE_NAMES_V1,
    FEATURE_NAMES_V2,
    derive_position_class,
    export_ranker,
    is_syzygy_override,
    level2_scores,
    ranker_predict,
    record_features,
    softmax,
)


def open_jsonl(path: Path):
    if str(path).endswith(".gz"):
        return gzip.open(path, "rt", encoding="utf-8")
    return path.open("r", encoding="utf-8")


def load_records(paths: list[Path]):
    records = []
    for p in paths:
        with open_jsonl(p) as f:
            for line in f:
                line = line.strip()
                if line:
                    records.append(json.loads(line))
    return records


def init_params(d: int, h: int, seed: int):
    rng = np.random.default_rng(seed)
    return {
        "W1": rng.normal(0.0, math.sqrt(2.0 / d), size=(d, h)),
        "b1": np.zeros(h, dtype=np.float64),
        "W2": rng.normal(0.0, math.sqrt(1.0 / h), size=(h, 1)),
        "b2": np.zeros(1, dtype=np.float64),
    }


def forward(params, X: np.ndarray):
    z1 = X @ params["W1"] + params["b1"]
    a1 = np.maximum(z1, 0.0)
    scores = (a1 @ params["W2"] + params["b2"]).reshape(-1)
    return scores, (X, z1, a1)


def listwise_loss_grad(params, batch: list[tuple[np.ndarray, np.ndarray]], temperature: float,
                       mse_weight: float = 0.0):
    total_loss = 0.0
    grads = {k: np.zeros_like(v) for k, v in params.items()}
    for X, target_exp in batch:
        scores, (X_in, z1, a1) = forward(params, X)
        q = softmax(scores)
        p = softmax(target_exp * temperature)
        loss = -float(np.sum(p * np.log(q + 1e-12)))
        dscores = (q - p).reshape(-1, 1)
        if mse_weight > 0.0:
            sig = 1.0 / (1.0 + np.exp(-scores))
            diff = sig - target_exp
            loss += mse_weight * float(np.mean(diff * diff))
            d_mse = (2.0 * mse_weight / max(1, scores.size) * diff * sig * (1.0 - sig)).reshape(-1, 1)
            dscores = dscores + d_mse
        total_loss += loss
        grads["W2"] += a1.T @ dscores
        grads["b2"] += np.sum(dscores, axis=0)
        da1 = dscores @ params["W2"].T
        dz1 = da1 * (z1 > 0.0)
        grads["W1"] += X_in.T @ dz1
        grads["b1"] += np.sum(dz1, axis=0)
    n = max(1, len(batch))
    for k in grads:
        grads[k] /= n
    return total_loss / n, grads


def build_eval_cache(records: list[dict]) -> dict:
    cache = {}
    for r in records:
        cands = r["candidates"]
        board = chess.Board(r["fen"])
        pos_class = derive_position_class(board, cands)
        base, gate = level2_scores(r, board, pos_class)
        target = np.array([float(c["oracle_expected"]) for c in cands], dtype=np.float64)
        sf_idx = 0
        for i, c in enumerate(cands):
            if c.get("in_sf", True) and c.get("sf_rank") == 1:
                sf_idx = i
                break
        cache[r["position_id"]] = {
            "base": base,
            "gate": gate,
            "syz_override": is_syzygy_override(r, board),
            "pos_class": pos_class,
            "target": target,
            "sf_idx": sf_idx,
            "best": float(np.max(target)),
        }
    return cache


def evaluate(params, records: list[dict], feature_version: int, temperature: float,
             feat_cache: dict, blend_weight: float = 0.25, threshold: float = 0.25,
             eval_cache: dict | None = None):
    n = len(records)
    if n == 0:
        return {"count": 0}
    total_loss = 0.0
    exact_top = 0
    optimal_tie = 0
    regret_model = 0.0
    regret_sf = 0.0
    regret_level2 = 0.0
    regret_blended = 0.0
    better_l2 = 0
    equal_l2 = 0
    worse_l2 = 0
    phase_counts = {"opening": 0, "middlegame": 0, "endgame": 0, "tactical": 0}
    phase_regret_model = {"opening": 0.0, "middlegame": 0.0, "endgame": 0.0, "tactical": 0.0}
    phase_regret_l2 = {"opening": 0.0, "middlegame": 0.0, "endgame": 0.0, "tactical": 0.0}

    for rec in records:
        pid = rec["position_id"]
        X = feat_cache[pid]
        scores, _ = forward(params, X)
        q = softmax(scores)
        cands = rec["candidates"]
        if eval_cache is not None and pid in eval_cache:
            aux = eval_cache[pid]
            target_exp = aux["target"]
            base = aux["base"]
            gate = aux["gate"]
            syz_override = aux["syz_override"]
            pos_class = aux["pos_class"]
            sf_idx = aux["sf_idx"]
            best_exp = aux["best"]
        else:
            target_exp = np.array([float(c["oracle_expected"]) for c in cands], dtype=np.float64)
            bool_board = chess.Board(rec["fen"])
            pos_class = derive_position_class(bool_board, cands)
            base, gate = level2_scores(rec, bool_board, pos_class)
            syz_override = is_syzygy_override(rec, bool_board)
            sf_idx = 0
            for i, c in enumerate(cands):
                if c.get("in_sf", True) and c.get("sf_rank") == 1:
                    sf_idx = i
                    break
            best_exp = float(np.max(target_exp))
        p = softmax(target_exp * temperature)
        total_loss += -float(np.sum(p * np.log(q + 1e-12)))

        chosen_idx = int(np.argmax(scores))
        if cands[chosen_idx]["move_uci"] == rec["oracle_best_move"]:
            exact_top += 1
        if abs(float(target_exp[chosen_idx]) - best_exp) < 1e-6:
            optimal_tie += 1
        reg_m = best_exp - float(target_exp[chosen_idx])
        regret_model += reg_m

        regret_sf += best_exp - float(target_exp[sf_idx])

        l2_idx = int(np.argmax(base - gate))
        reg_l2 = best_exp - float(target_exp[l2_idx])
        regret_level2 += reg_l2

        # C++ blended inference simulation (Syzygy override inside 5-piece endgames).
        max_prob = float(np.max(q))
        if (not syz_override) and blend_weight > 0.0 and max_prob >= threshold:
            sig = 1.0 / (1.0 + np.exp(-scores))
            fused = (1.0 - blend_weight) * base + blend_weight * sig - gate
        else:
            fused = base - gate
        b_idx = int(np.argmax(fused))
        regret_blended += best_exp - float(target_exp[b_idx])

        if reg_m < reg_l2 - 1e-9:
            better_l2 += 1
        elif reg_m > reg_l2 + 1e-9:
            worse_l2 += 1
        else:
            equal_l2 += 1
        phase_counts[pos_class] = phase_counts.get(pos_class, 0) + 1
        phase_regret_model[pos_class] = phase_regret_model.get(pos_class, 0.0) + reg_m
        phase_regret_l2[pos_class] = phase_regret_l2.get(pos_class, 0.0) + reg_l2

    per_phase = {}
    for pk, cnt in phase_counts.items():
        if cnt > 0:
            per_phase[pk] = {
                "count": cnt,
                "mean_regret_model": round(phase_regret_model[pk] / cnt, 6),
                "mean_regret_level2": round(phase_regret_l2[pk] / cnt, 6),
            }
    return {
        "count": n,
        "loss": round(total_loss / n, 5),
        "exact_top1_acc": round(exact_top / n, 4),
        "optimal_tie_acc": round(optimal_tie / n, 4),
        "mean_regret_model": round(regret_model / n, 6),
        "mean_regret_sf_top1": round(regret_sf / n, 6),
        "mean_regret_level2": round(regret_level2 / n, 6),
        "mean_regret_rank_blended": round(regret_blended / n, 6),
        "vs_level2_better_equal_worse": [better_l2, equal_l2, worse_l2],
        "per_phase": per_phase,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", nargs="+", required=True)
    ap.add_argument("--out", default=str(HOME / "models" / "maxxen1.0.0.ranker"))
    ap.add_argument("--feature-version", type=int, choices=[1, 2], default=2)
    ap.add_argument("--hidden", type=int, default=0)
    ap.add_argument("--epochs", type=int, default=80)
    ap.add_argument("--lr", type=float, default=0.01)
    ap.add_argument("--weight-decay", type=float, default=1e-4)
    ap.add_argument("--mse-weight", type=float, default=0.0)
    ap.add_argument("--batch-size", type=int, default=32)
    ap.add_argument("--temperature", type=float, default=12.0)
    ap.add_argument("--eval-weight", type=float, default=0.25)
    ap.add_argument("--eval-threshold", type=float, default=0.25)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    hidden = args.hidden if args.hidden > 0 else (64 if args.feature_version == 2 else 32)
    paths = [Path(p) for p in args.data]
    records = load_records(paths)
    train = [r for r in records if r.get("split") == "train"]
    val = [r for r in records if r.get("split") == "val"]
    test = [r for r in records if r.get("split") == "test"]
    if not train:
        train = records

    feat_cache = {}
    target_cache = {}
    for r in records:
        feat_cache[r["position_id"]] = record_features(r, args.feature_version)
        target_cache[r["position_id"]] = np.array(
            [float(c["oracle_expected"]) for c in r["candidates"]], dtype=np.float64
        )
    eval_cache = build_eval_cache(records)

    rng = np.random.default_rng(args.seed)
    d = len(FEATURE_NAMES_V1 if args.feature_version == 1 else FEATURE_NAMES_V2)
    params = init_params(d, hidden, args.seed)
    m = {k: np.zeros_like(v) for k, v in params.items()}
    v = {k: np.zeros_like(v) for k, v in params.items()}
    beta1, beta2, eps = 0.9, 0.999, 1e-8
    step = 0
    t0 = time.time()
    history = []
    best_val = None
    best_params = {k: val_k.copy() for k, val_k in params.items()}

    for epoch in range(1, args.epochs + 1):
        order = rng.permutation(len(train))
        epoch_loss = 0.0
        n_batches = 0
        for bstart in range(0, len(order), args.batch_size):
            batch = []
            for idx in order[bstart : bstart + args.batch_size]:
                pid = train[idx]["position_id"]
                batch.append((feat_cache[pid], target_cache[pid]))
            loss, grads = listwise_loss_grad(params, batch, args.temperature, args.mse_weight)
            epoch_loss += loss
            n_batches += 1
            step += 1
            for k in params:
                g = grads[k] + args.weight_decay * params[k]
                m[k] = beta1 * m[k] + (1 - beta1) * g
                v[k] = beta2 * v[k] + (1 - beta2) * (g * g)
                mhat = m[k] / (1 - beta1**step)
                vhat = v[k] / (1 - beta2**step)
                params[k] -= args.lr * mhat / (np.sqrt(vhat) + eps)
        val_metrics = evaluate(
            params, val, args.feature_version, args.temperature, feat_cache,
            args.eval_weight, args.eval_threshold, eval_cache,
        ) if val else {}
        if val_metrics and val_metrics.get("count", 0) > 0:
            if best_val is None or val_metrics["loss"] < best_val:
                best_val = val_metrics["loss"]
                best_params = {k: val_k.copy() for k, val_k in params.items()}
        if epoch == 1 or epoch % 10 == 0 or epoch == args.epochs:
            history.append({
                "epoch": epoch,
                "train_loss": round(epoch_loss / max(1, n_batches), 5),
                "val": val_metrics,
            })

    if best_val is not None:
        params = best_params
    out_path = Path(args.out)
    export_ranker(params, out_path, hidden, args.feature_version)
    report = {
        "feature_version": args.feature_version,
        "feature_dim": d,
        "hidden_dim": hidden,
        "epochs": args.epochs,
        "lr": args.lr,
        "weight_decay": args.weight_decay,
        "mse_weight": args.mse_weight,
        "temperature": args.temperature,
        "eval_weight": args.eval_weight,
        "eval_threshold": args.eval_threshold,
        "train_records": len(train),
        "val_records": len(val),
        "test_records": len(test),
        "model_path": str(out_path),
        "elapsed_sec": round(time.time() - t0, 2),
        "val_metrics": evaluate(params, val, args.feature_version, args.temperature, feat_cache,
                                args.eval_weight, args.eval_threshold, eval_cache) if val else {"count": 0},
        "test_metrics": evaluate(params, test, args.feature_version, args.temperature, feat_cache,
                                 args.eval_weight, args.eval_threshold, eval_cache) if test else {"count": 0},
        "train_metrics": evaluate(params, train, args.feature_version, args.temperature, feat_cache,
                                  args.eval_weight, args.eval_threshold, eval_cache),
        "history_tail": history[-3:],
    }
    report_path = out_path.with_suffix(".report.json")
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
