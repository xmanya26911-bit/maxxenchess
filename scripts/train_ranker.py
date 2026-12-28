#!/usr/bin/env python3
"""Train the MAXXEN 1.0.0 candidate-ranking model (Level 3) from OracleCandidate v1 shards.

Model: shared listwise MLP over engineered candidate features (numpy implementation),
trained with Adam on soft oracle_expected distributions. Exports a compact text weight
file (`maxxen1.0.0.ranker`) designed for fast CPU inference in C++.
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
sys.path.insert(0, str(HOME / "tools" / "pylibs"))

import chess  # noqa: E402
import numpy as np  # noqa: E402

PIECE_VALUES = {chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}

FEATURE_NAMES = [
    "ply_norm",
    "phase_opening",
    "phase_middlegame",
    "phase_endgame",
    "material_norm",
    "white_to_move",
    "in_check",
    "sf_rank_inv",
    "is_sf_top",
    "sf_cp_norm",
    "sf_has_cp",
    "sf_mate_norm",
    "sf_has_mate",
    "sf_wdl_win",
    "sf_wdl_draw",
    "sf_wdl_loss",
    "sf_pv_len_norm",
    "sf_depth_norm",
    "is_capture",
    "is_check",
    "is_castle",
    "is_promotion",
    "is_en_passant",
    "syz_has",
    "syz_wdl_norm",
    "syz_dtz_norm",
    "sf_rank_gap_norm",
    "sf_cp_minus_top_norm",
]


def clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def open_jsonl(path: Path):
    if str(path).endswith(".gz"):
        return gzip.open(path, "rt", encoding="utf-8")
    return path.open("r", encoding="utf-8")


def non_pawn_material(board: chess.Board) -> int:
    total = 0
    for pt, val in PIECE_VALUES.items():
        total += (len(board.pieces(pt, chess.WHITE)) + len(board.pieces(pt, chess.BLACK))) * val
    return total


def move_flags(board: chess.Board, move_uci: str):
    try:
        mv = chess.Move.from_uci(move_uci)
        if mv not in board.legal_moves:
            return (0.0, 0.0, 0.0, 0.0, 0.0)
        cap = 1.0 if board.is_capture(mv) else 0.0
        castle = 1.0 if board.is_castling(mv) else 0.0
        ep = 1.0 if board.is_en_passant(mv) else 0.0
        promo = 1.0 if mv.promotion is not None else 0.0
        b2 = board.copy(stack=False)
        b2.push(mv)
        chk = 1.0 if b2.is_check() else 0.0
        return (cap, chk, castle, promo, ep)
    except Exception:
        return (0.0, 0.0, 0.0, 0.0, 0.0)


def record_features(rec: dict) -> np.ndarray:
    board = chess.Board(rec["fen"])
    ply_norm = min(rec.get("ply", 0), 120) / 120.0
    phase = rec.get("phase", "middlegame")
    phase_opening = 1.0 if phase == "opening" else 0.0
    phase_mid = 1.0 if phase == "middlegame" else 0.0
    phase_end = 1.0 if phase == "endgame" else 0.0
    material_norm = non_pawn_material(board) / 62.0
    white_to_move = 1.0 if board.turn == chess.WHITE else 0.0
    in_check = 1.0 if board.is_check() else 0.0

    cands = rec["candidates"]
    top_sf_cp = None
    for c in cands:
        if c.get("sf_rank") == 1 and c.get("sf_cp") is not None:
            top_sf_cp = float(c["sf_cp"])
            break

    rows = []
    for c in cands:
        sf_rank = int(c.get("sf_rank", 1))
        sf_cp = c.get("sf_cp")
        sf_mate = c.get("sf_mate")
        sf_wdl = c.get("sf_wdl")
        if sf_wdl:
            w, d, l = float(sf_wdl[0]), float(sf_wdl[1]), float(sf_wdl[2])
        else:
            w = d = l = 0.5
        cap, chk, castle, promo, ep = move_flags(board, c["move_uci"])
        syz_wdl = c.get("syzygy_wdl")
        syz_dtz = c.get("syzygy_dtz")
        cp_minus_top = 0.0
        if sf_cp is not None and top_sf_cp is not None:
            cp_minus_top = clamp(float(sf_cp) - top_sf_cp, -500.0, 500.0) / 500.0
        row = [
            ply_norm,
            phase_opening,
            phase_mid,
            phase_end,
            material_norm,
            white_to_move,
            in_check,
            1.0 / max(1, sf_rank),
            1.0 if sf_rank == 1 else 0.0,
            clamp(float(sf_cp), -1000.0, 1000.0) / 1000.0 if sf_cp is not None else 0.0,
            1.0 if sf_cp is not None else 0.0,
            clamp(float(sf_mate), -10.0, 10.0) / 10.0 if sf_mate is not None else 0.0,
            1.0 if sf_mate is not None else 0.0,
            w, d, l,
            min(len(c.get("sf_pv") or []), 12) / 12.0,
            min(int(c.get("sf_depth") or 0), 30) / 30.0,
            cap, chk, castle, promo, ep,
            1.0 if syz_wdl is not None else 0.0,
            clamp(float(syz_wdl) / 2.0, -1.0, 1.0) if syz_wdl is not None else 0.0,
            clamp(float(syz_dtz or 0.0), -50.0, 50.0) / 50.0,
            min(sf_rank - 1, 4) / 4.0,
            cp_minus_top,
        ]
        rows.append(row)
    return np.array(rows, dtype=np.float64)


def softmax(x: np.ndarray) -> np.ndarray:
    x = x - np.max(x)
    e = np.exp(x)
    return e / np.sum(e)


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


def listwise_loss_grad(params, batch: list[tuple[np.ndarray, np.ndarray]], temperature: float):
    total_loss = 0.0
    grads = {k: np.zeros_like(v) for k, v in params.items()}
    for X, target_exp in batch:
        scores, (X_in, z1, a1) = forward(params, X)
        q = softmax(scores)
        p = softmax(target_exp * temperature)
        loss = -float(np.sum(p * np.log(q + 1e-12)))
        total_loss += loss
        dscores = (q - p).reshape(-1, 1)  # dL/dscores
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


def evaluate(params, records: list[dict], temperature: float):
    n = len(records)
    if n == 0:
        return {"count": 0}
    total_loss = 0.0
    exact_top = 0
    optimal_tie = 0
    regret_model = 0.0
    regret_sf = 0.0
    for rec in records:
        X = record_features(rec)
        scores, _ = forward(params, X)
        q = softmax(scores)
        cands = rec["candidates"]
        target_exp = np.array([float(c["oracle_expected"]) for c in cands], dtype=np.float64)
        p = softmax(target_exp * temperature)
        total_loss += -float(np.sum(p * np.log(q + 1e-12)))
        best_exp = float(np.max(target_exp))
        chosen_idx = int(np.argmax(scores))
        if cands[chosen_idx]["move_uci"] == rec["oracle_best_move"]:
            exact_top += 1
        if abs(float(target_exp[chosen_idx]) - best_exp) < 1e-6:
            optimal_tie += 1
        regret_model += best_exp - float(target_exp[chosen_idx])
        # SF top-1 baseline (sf_rank == 1, else first)
        sf_idx = 0
        for i, c in enumerate(cands):
            if c.get("sf_rank") == 1:
                sf_idx = i
                break
        regret_sf += best_exp - float(target_exp[sf_idx])
    return {
        "count": n,
        "loss": round(total_loss / n, 5),
        "exact_top1_acc": round(exact_top / n, 4),
        "optimal_tie_acc": round(optimal_tie / n, 4),
        "mean_regret_model": round(regret_model / n, 6),
        "mean_regret_sf_top1": round(regret_sf / n, 6),
    }


def export_ranker(params, path: Path, hidden_dim: int):
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "MAXXENRANKER 1",
        f"input_dim {params['W1'].shape[0]}",
        f"hidden_dim {hidden_dim}",
        "features " + ",".join(FEATURE_NAMES),
        "W1 " + " ".join(f"{v:.8g}" for v in params["W1"].reshape(-1)),
        "b1 " + " ".join(f"{v:.8g}" for v in params["b1"].reshape(-1)),
        "W2 " + " ".join(f"{v:.8g}" for v in params["W2"].reshape(-1)),
        "b2 " + " ".join(f"{v:.8g}" for v in params["b2"].reshape(-1)),
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", nargs="+", required=True)
    ap.add_argument("--out", default=str(HOME / "models" / "maxxen1.0.0.ranker"))
    ap.add_argument("--hidden", type=int, default=32)
    ap.add_argument("--epochs", type=int, default=80)
    ap.add_argument("--lr", type=float, default=0.01)
    ap.add_argument("--batch-size", type=int, default=32)
    ap.add_argument("--temperature", type=float, default=12.0)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    paths = [Path(p) for p in args.data]
    records = load_records(paths)
    train = [r for r in records if r.get("split") == "train"]
    val = [r for r in records if r.get("split") == "val"]
    test = [r for r in records if r.get("split") == "test"]
    # Fallback if a small shard has only train/val: deterministically split by family if needed.
    if not train:
        train = records
    feat_cache = {}
    for r in records:
        rows = record_features(r)
        target = np.array([float(c["oracle_expected"]) for c in r["candidates"]], dtype=np.float64)
        feat_cache[r["position_id"]] = (rows, target)

    rng = np.random.default_rng(args.seed)
    d = len(FEATURE_NAMES)
    params = init_params(d, args.hidden, args.seed)
    m = {k: np.zeros_like(v) for k, v in params.items()}
    v = {k: np.zeros_like(v) for k, v in params.items()}
    beta1, beta2, eps = 0.9, 0.999, 1e-8
    step = 0
    t0 = time.time()
    history = []
    best_val = None
    best_params = {k: v.copy() for k, v in params.items()}

    for epoch in range(1, args.epochs + 1):
        order = rng.permutation(len(train))
        epoch_loss = 0.0
        n_batches = 0
        for bstart in range(0, len(order), args.batch_size):
            batch = []
            for idx in order[bstart : bstart + args.batch_size]:
                X, target = feat_cache[train[idx]["position_id"]]
                batch.append((X, target))
            loss, grads = listwise_loss_grad(params, batch, args.temperature)
            epoch_loss += loss
            n_batches += 1
            step += 1
            for k in params:
                g = grads[k] + 1e-5 * params[k]
                m[k] = beta1 * m[k] + (1 - beta1) * g
                v[k] = beta2 * v[k] + (1 - beta2) * (g * g)
                mhat = m[k] / (1 - beta1 ** step)
                vhat = v[k] / (1 - beta2 ** step)
                params[k] -= args.lr * mhat / (np.sqrt(vhat) + eps)
        val_metrics = evaluate(params, val, args.temperature) if val else {}
        if val_metrics and val_metrics.get("count", 0) > 0:
            if best_val is None or val_metrics["loss"] < best_val:
                best_val = val_metrics["loss"]
                best_params = {k: v.copy() for k, v in params.items()}
        if epoch == 1 or epoch % 10 == 0 or epoch == args.epochs:
            history.append({"epoch": epoch, "train_loss": round(epoch_loss / max(1, n_batches), 5), "val": val_metrics})

    if best_val is not None:
        params = best_params
    out_path = Path(args.out)
    export_ranker(params, out_path, args.hidden)
    report = {
        "train_records": len(train),
        "val_records": len(val),
        "test_records": len(test),
        "feature_dim": d,
        "hidden_dim": args.hidden,
        "epochs": args.epochs,
        "temperature": args.temperature,
        "model_path": str(out_path),
        "elapsed_sec": round(time.time() - t0, 2),
        "val_metrics": evaluate(params, val, args.temperature),
        "test_metrics": evaluate(params, test, args.temperature),
        "train_metrics": evaluate(params, train, args.temperature),
        "history_tail": history[-3:],
    }
    report_path = out_path.with_suffix(".report.json")
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
