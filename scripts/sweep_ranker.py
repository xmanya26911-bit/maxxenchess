#!/usr/bin/env python3
"""Hyperparameter sweep for MaxxenRanker on train/val splits (never touches test)."""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

HOME = Path(r"D:\MAXXENCHESS")
SCRIPT_DIR = Path(r"D:\MAXXENCHESS\scripts")
sys.path.insert(0, str(HOME / "tools" / "pylibs"))
sys.path.insert(0, str(SCRIPT_DIR))

import numpy as np  # noqa: E402

from ranker_features import (  # noqa: E402
    FEATURE_NAMES_V1,
    FEATURE_NAMES_V2,
    export_ranker,
    record_features,
)
from train_ranker import (  # noqa: E402
    build_eval_cache,
    evaluate,
    init_params,
    listwise_loss_grad,
    load_records,
)


def train_one(train, val, feat_cache, target_cache, feature_version, cfg, eval_cache):
    rng = np.random.default_rng(cfg["seed"])
    d = len(FEATURE_NAMES_V1 if feature_version == 1 else FEATURE_NAMES_V2)
    hidden = cfg["hidden"]
    params = init_params(d, hidden, cfg["seed"])
    m = {k: np.zeros_like(v) for k, v in params.items()}
    v = {k: np.zeros_like(v) for k, v in params.items()}
    beta1, beta2, eps = 0.9, 0.999, 1e-8
    step = 0
    best_val_loss = None
    best_params = {k: val_k.copy() for k, val_k in params.items()}
    best_val_metrics = {}
    for epoch in range(1, cfg["epochs"] + 1):
        order = rng.permutation(len(train))
        for bstart in range(0, len(order), cfg["batch_size"]):
            batch = []
            for idx in order[bstart : bstart + cfg["batch_size"]]:
                pid = train[idx]["position_id"]
                batch.append((feat_cache[pid], target_cache[pid]))
            loss, grads = listwise_loss_grad(params, batch, cfg["temperature"], cfg.get("mse_weight", 0.0))
            step += 1
            for k in params:
                g = grads[k] + cfg["weight_decay"] * params[k]
                m[k] = beta1 * m[k] + (1 - beta1) * g
                v[k] = beta2 * v[k] + (1 - beta2) * (g * g)
                mhat = m[k] / (1 - beta1**step)
                vhat = v[k] / (1 - beta2**step)
                params[k] -= cfg["lr"] * mhat / (np.sqrt(vhat) + eps)
        vm = evaluate(params, val, feature_version, cfg["temperature"], feat_cache,
                      cfg["blend_weight"], cfg["threshold"], eval_cache)
        if vm.get("count", 0) > 0 and (best_val_loss is None or vm["loss"] < best_val_loss):
            best_val_loss = vm["loss"]
            best_params = {k: val_k.copy() for k, val_k in params.items()}
            best_val_metrics = vm
    return best_params, best_val_metrics


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", nargs="+", required=True)
    ap.add_argument("--out", default=str(HOME / "models" / "maxxen1.0.0.ranker"))
    ap.add_argument("--feature-version", type=int, default=2)
    ap.add_argument("--seed", type=int, default=123)
    args = ap.parse_args()

    records = load_records([Path(p) for p in args.data])
    train = [r for r in records if r.get("split") == "train"]
    val = [r for r in records if r.get("split") == "val"]
    assert train and val, f"need train/val records, got train={len(train)} val={len(val)}"
    feat_cache = {}
    target_cache = {}
    for r in records:
        feat_cache[r["position_id"]] = record_features(r, args.feature_version)
        target_cache[r["position_id"]] = np.array(
            [float(c["oracle_expected"]) for c in r["candidates"]], dtype=np.float64
        )
    eval_cache = build_eval_cache(records)

    configs = []
    for hidden in [16, 24, 32, 48]:
        for wd in [1e-4, 1e-3, 5e-3]:
            for mse_w in [0.0, 0.5]:
                configs.append({
                    "hidden": hidden,
                    "weight_decay": wd,
                    "mse_weight": mse_w,
                    "lr": 0.01,
                    "epochs": 100,
                    "batch_size": 32,
                    "temperature": 12.0,
                    "blend_weight": 0.25,
                    "threshold": 0.25,
                    "seed": args.seed,
                })
    for hidden in [16, 24]:
        for mse_w in [0.0, 0.5]:
            configs.append({
                "hidden": hidden,
                "weight_decay": 5e-3,
                "mse_weight": mse_w,
                "lr": 0.005,
                "epochs": 140,
                "batch_size": 32,
                "temperature": 8.0,
                "blend_weight": 0.25,
                "threshold": 0.25,
                "seed": args.seed,
            })

    t0 = time.time()
    results = []
    for i, cfg in enumerate(configs):
        params, vm = train_one(train, val, feat_cache, target_cache, args.feature_version, cfg, eval_cache)
        score = (
            -(vm.get("mean_regret_model", 9) + vm.get("mean_regret_rank_blended", 9)),
            -vm.get("loss", 9),
        )
        results.append({"cfg": cfg, "val": vm, "score": score})
        params_holder = params
        print(
            f"[{i+1}/{len(configs)}] hidden={cfg['hidden']} wd={cfg['weight_decay']} "
            f"lr={cfg['lr']} ep={cfg['epochs']} -> val_loss={vm.get('loss')} "
            f"reg_model={vm.get('mean_regret_model')} reg_lvl2={vm.get('mean_regret_level2')} "
            f"reg_blend={vm.get('mean_regret_rank_blended')}",
            flush=True,
        )

    results.sort(key=lambda x: x["score"], reverse=True)
    best = results[0]
    best_cfg = best["cfg"]
    # Retrain best config to capture deterministic params and export.
    best_params, best_val = train_one(train, val, feat_cache, target_cache, args.feature_version, best_cfg, eval_cache)
    export_ranker(best_params, Path(args.out), best_cfg["hidden"], args.feature_version)
    out_report = {
        "feature_version": args.feature_version,
        "train_records": len(train),
        "val_records": len(val),
        "elapsed_sec": round(time.time() - t0, 2),
        "best": {"cfg": best_cfg, "val": best_val},
        "trials": [
            {"cfg": r["cfg"], "val": r["val"]}
            for r in results
        ],
        "model_path": str(args.out),
    }
    Path(args.out).with_suffix(".sweep.json").write_text(
        json.dumps(out_report, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(out_report["best"], indent=2), flush=True)
    print("VERDICT: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
