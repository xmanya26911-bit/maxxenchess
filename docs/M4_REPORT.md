# M4 Report — Level 3 `MaxxenRanker`, Feature v2, Fathom Syzygy & Hybrid Match

**Milestone:** M4 core complete (functional tests `test_m4_ranker.py`, `test_ranker_parity.py`, held-out `eval_ranker.py`, and hybrid CuteChess match — see verification evidence below)
**Date (UTC):** 2026-12-28 / 2026-12-29
**Hardware profile:** Local Windows Ryzen 5 5600GT (6C/12T AVX2), 7.4 GB RAM, AMD Radeon iGPU (no CUDA). Lc0 local profile is protocol/feature smoke only (`onnx-cpu` + T1-256x10 net); production CUDA BT4-it332 remains staged for Kaggle/Linux verification.

---

## 1. Implemented Components

| Module | Responsibility |
|---|---|
| `third_party/fathom/` | Vendored MIT Fathom Syzygy probing library (`jdart1/Fathom` commit `c9c6fef0dddc05d2e242c183acf5833149ab676d`), built as static `fathom` library (`TB_NO_THREADS`). |
| `include/maxxen/syzygy.hpp` / `src/syzygy.cpp` | C++ wrapper `SyzygyTablebase` over Fathom: `probeWdl` (STP POV `[-2,+2]`) and `probeAfterMove` (mover POV WDL/DTZ, checkmate/stalemate/insufficient-material handling). |
| `include/maxxen/ranker.hpp` / `src/ranker.cpp` | `RankerModel`: loads `MAXXENRANKER 1` (28-feature) and `MAXXENRANKER 2` (49-feature) text weight models, validates exact feature schema, computes feature vectors (including SF/Lc0 fields, static move/tactical features, Syzygy WDL/DTZ, cross-engine agreement and position context) and MLP logits in ~0.001 ms/position. |
| `include/maxxen/fusion.hpp` / `src/fusion.cpp` | Added Level 3 ranker blending (`(1-w)*base + w*sigmoid(logit) - gatePenalty`), confidence fallback threshold, Syzygy exact endgame routing for ≤5-piece roots with DTZ tie-break (ranker bypassed inside exact TB roots), enlarged safety gates retained. |
| `src/logger.cpp` | Logs `sf19_wdl`, `lc0_cp`, `lc0_mate`, `lc0_depth`, `lc0_policy`, `syzygy_wdl`, `syzygy_dtz`, `ranker_logit`, `ranker_prob`, `ranker_used`, and fusion `ranker_weight`/`ranker_used`/`syzygy_used`. |
| `include/maxxen/engine_supervisor.hpp` / `src/engine_supervisor.cpp` | Initializes ranker and Fathom Syzygy at startup (`ranker loaded`, `syzygy loaded max_pieces=5`), passes both to `fuseCandidates`. |
| `config/maxxen.toml` / `config/maxxen.toml.template` | `[ranker]` section (`enabled`, `model`, `weight_ranker`, `confidence_fallback_threshold`). |
| `scripts/ranker_features.py` | Shared Python feature v1/v2 extractors (parity with C++), Level-2 heuristic simulation (including Syzygy routing), model export/load/inference. |
| `scripts/oracle_label.py` | Refactored candidate probe helper `score_candidate_move`; records `in_sf` and `sf_wdl`; progress logging. |
| `scripts/label_lc0.py` | Direct-UCI Lc0 MultiPV labeling: attaches per-candidate Lc0 rank/cp/mate/WDL/nodes/depth/PV, adds Lc0-only candidate moves, deep-probes new moves with SF19 + Syzygy; supports parallel worker shards and local onnx-cpu or CUDA backends. |
| `scripts/train_ranker.py` | v1/v2 feature support, listwise softmax + optional MSE calibration loss, L2 weight decay, Level-2/SF-top1/blended regret evaluation, cached eval tables. |
| `scripts/sweep_ranker.py` | Validation-only 28-config hyperparameter sweep (train/val only; never touches test). |
| `scripts/eval_ranker.py` | Held-out split evaluator against SF top-1 and Level-2 heuristic baselines with C++ fusion simulation. |
| `scripts/run_sprt.py` | CuteChess SPRT/ablation match runner with temp config generation, fixed `st` or `tc` controls, PGN/report archival and optional H: lake staging. |
| `scripts/kaggle_watch_lc0.py` | Non-repushing Kaggle kernel watcher/downloader. |
| `tests/ranker_cli.cpp`, `tests/test_ranker_parity.py` | C++ feature/logit parity CLI + 80-record parity harness. |
| `tests/test_m4_ranker.py`, `tests/test_m4_end_to_end.py`, `tests/_m4_live_syzygy.py` | M4 acceptance tests: C++ unit tests, live hybrid ranker active/fallback, live Syzygy routing, parity, held-out eval, and 2-game CuteChess hybrid match. |

---

## 2. Dataset & Training Results

### A. Deep oracle labeling + local Lc0 feature attachment
- Positions: 1,000 from M3 seed (`stage/positions/m3_seed_1000.jsonl`), oracle SF19 MultiPV=5 at depth 14 with per-candidate probe depth 18 + 5-piece Syzygy.
- Result: **998 labeled** (2 worker errors), splits `train: 739 / val: 167 / test: 92`, phases `opening: 106 / middlegame: 806 / endgame: 86`, `syzygy_labeled: 66`, elapsed **1,293.79 s** (4 parallel workers).
- Lc0 local feature pass (`label_lc0.py`, `onnx-cpu` T1 net, MultiPV=3, 300 ms movetime, 3 workers): **998 records, 0 errors**, `2,956` Lc0 candidate fields attached, **615 Lc0-only candidates** added and deep-probed at the same record probe depth 18; elapsed **308.27 s**.
- Schema validation: `OK records=998 schema=oracle_candidate_v1` -> `VERDICT: PASS`.
- Archived to `H:\MAXXENCHESS\labeled\oracle_q\m4_seed_1000_sf14_p18_lc0t1.jsonl.gz` (333,431 B, SHA-256 `d37831c3c78b2638e87a72b8bbdd989bb74c7928504cba071408b8711372fd61`, manifest `labeled-oracle-q-m4-seed-1000.json`, verified).
- Next batch: 3,000 additional diverse positions generated (`stage/positions/m4_positions_3000.jsonl`, 299 opening / 2,410 middlegame / 291 endgame) for the next flywheel round.

### B. Hyperparameter sweep (val-only) and selected model
- Sweep: 28 configs (hidden 16/24/32/48, weight decay 1e-4/1e-3/5e-3, MSE weight 0/0.5, lr 0.01/0.005, epochs 100/140, temp 12/8), selection by validation regret + loss; test untouched during sweep.
- Selected config: `feature_version=2` (49 features), `hidden=24`, `weight_decay=0.005`, `mse_weight=0.0`, `lr=0.01`, `epochs=100`, `batch_size=32`, `temperature=12.0`, `seed=123`.
- Exported model: `models/maxxen1.0.0.ranker` (17,195 B, `MAXXENRANKER 2`, SHA-256 `4c5e99a1d85f727689413c072636bcb34a866321f91328c560f8821c6710fc5d`), archived as `H:\MAXXENCHESS\models\releases\m4_maxxen_ranker_v2_sf14_lc0t1.ranker`.

Held-out **test** metrics (`eval_ranker.py --split test --blend-weight 0.25 --threshold 0.25`):

| Arbiter | Mean oracle regret | Optimal-tie accuracy |
|---|---:|---:|
| SF19 top-1 | 0.005353 | 0.9022 |
| Level-2 heuristic (SF+Lc0 default weights, weak local Lc0) | 0.008413 | 0.9022 |
| Ranker pure (argmax logit) | **0.005353** | 0.9022 |
| Ranker blended (C++ formula, w=0.25, threshold=0.25) | **0.004929** | **0.9130** |

- Pure ranker ties SF19 top-1 and strictly beats Level-2 heuristic (`0.005353 < 0.008413`); deployed blended ranker beats both (`0.004929`, optimal-tie 91.30%), vs Level-2 `better/equal/worse = [1, 90, 1]`.
- Validation split (used for selection): Level-2 `0.002416`, SF top-1 `0.001093`, pure ranker `0.001093`, blended `0.001778` (`better/equal/worse = [4, 161, 2]`).
- Honest caveat: local Lc0 T1 smoke net at 1–3 nodes is weak; the ranker learned to hedge/downweight noisy local Lc0 features against deep SF labels. Real BT4 CUDA features/labels require Kaggle GPU completion (see Section 4).

---

## 3. Verification Evidence

### A. C++ unit tests (`build/maxxen_fusion_tests.exe`)
- `FUSION_UNIT_TESTS_PASS`
- `RANKER_UNIT_TESTS_PASS latency_ms=0.0023918 version=2` (v2 model, ~2.4 µs per position, far below the `< 2 ms` target; v1 was 0.0013 ms).
- `SYZYGY_UNIT_TESTS_PASS` — Fathom `KRvK` WDL `+2`, `KvK` WDL `0`, `KRvK h1h8` mover WDL `+2` DTZ `+28` matching python-chess; KQK fusion routing picks winning `e1f2` over drawing `d1d5` and marks `syzygy_wdl=0`.

### B. Python↔C++ feature parity (`tests/test_ranker_parity.py`)
- On 80 real SF+Lc0 records (443 candidates): `max_abs_diff=4.985e-12`, `mean_abs_diff=2.022e-12`, `mismatches=0` -> `VERDICT: PASS`.

### C. Live hybrid + ranker + fallback + Syzygy (`tests/test_m4_ranker.py`)
- Unit tests PASS; live hybrid ranker active (weight 0.35 threshold 0): `ranker=1 w_rank=0.35 syz=0`, schema PASS (`ranker_used=True`, `ranker_weight=0.35`, logits/probs present).
- Confidence fallback (threshold 0.99): `ranker=0 w_rank=0.00`, schema PASS.
- Live Syzygy 3-piece position `8/8/8/8/4k3/8/8/3QK3 w - - 0 1`: chosen `d1d6`, verified winning (`wdl_mover=+2`), telemetry `syz=1 ranker=0`, log `syzygy_used=True`, schema PASS.

### D. Hybrid CuteChess match with ranker active
- `run_sprt.py --name m4_hybrid_match --matchup maxxen_vs_sf --games 2 --st 1 --book dev_16.epd --sf-threads 2 --sf-hash 128 --ranker-enabled --ranker-weight 0.25 --ranker-threshold 0.25 --log-all`
- **Completed cleanly in 350.48 s**: 2 games, **0 wins / 1 draw / 1 loss** (`Maxxen` white game 1 `1/2-1/2`; `Stockfish19` white game 2 mated `Maxxen` in 68 moves; no time forfeits, crashes, or illegal moves; `VERDICT: PASS`).
- Clean functional validation only: local `onnx-cpu` T1 Lc0 is a protocol/feature smoke net, not a strength claim.
- Logs: **172 records**, all validated by `validate_candidate_record.py` (`OK records=172 schema=candidate_record_v1`, `VERDICT: PASS`); **`ranker_used` in 135 records**, **`syzygy_used` in 11 records**.
- Archived PGN: `H:\MAXXENCHESS\sprt\m4\m4_hybrid_match.pgn` (6,900 B, SHA-256 `f6de4afe80cc41a364f4c0e54a9204a25b70f39b7ee4066447d533bb3e3475ff`, manifest `sprt-m4-hybrid-match.json`); match report `sprt-m4-hybrid-match-report.json`; logs `H:\MAXXENCHESS\disagreements\m4\m4_hybrid_match_logs.jsonl.gz` (64,214 B, SHA-256 `aa019613b0d451347590c13062f0cb23d319f28cd5593db09bd22e74d38fa122`, manifest `m4-hybrid-match-logs.json`).

### E. H: Data Lake Staging (SHA-256 verified)
- `labeled/oracle_q/m4_seed_1000_sf14_p18_lc0t1.jsonl.gz` + manifest `labeled-oracle-q-m4-seed-1000.json` — verified (998 records).
- `models/releases/m4_maxxen_ranker_v2_sf14_lc0t1.ranker` + manifest `ranker-m4-v2-sf14-lc0t1.json` — verified (17,195 B).
- `models/releases/m4_ranker_v2_eval.json` + manifest `ranker-m4-v2-eval.json`; `models/releases/m4_ranker_v2_report.json` + manifest `ranker-m4-v2-report-full.json`; `models/checkpoints/m4_sweep_results.json` + manifest `ranker-m4-v2-sweep.json` — verified.
- `raw/config/baselines_m4.lock` + manifest `baseline-lock-m4.json` — verified (9,388 B, SHA-256 `a21994cfa5287a36db668c693e8c66e6aea550e87555868e6d1510aeb6700464`, includes ranker hash/metrics and Fathom vendor hashes).
- `sprt/m4/m4_hybrid_match.pgn` (`sprt-m4-hybrid-match.json`), `sprt/m4/m4_hybrid_match_report.json` (`sprt-m4-hybrid-match-report.json`), `disagreements/m4/m4_hybrid_match_logs.jsonl.gz` (`m4-hybrid-match-logs.json`) — verified.

### F. Regression Suite After M4 + Lock Update
- `build/maxxen_fusion_tests.exe`: `FUSION_UNIT_TESTS_PASS`, `RANKER_UNIT_TESTS_PASS latency_ms=0.0023918 version=2`, `SYZYGY_UNIT_TESTS_PASS`.
- `tests/test_m4_end_to_end.py --skip-match`: `VERDICT: PASS` (unit/live hybrid/fallback/Syzygy, parity 80 records max diff 4.985e-12, held-out eval PASS).
- `tests/test_m1_uci.py`: `VERDICT: PASS` (all 7 tests, CuteChess 2-game 13.0s `['0-1','1-0']`).
- `tests/test_m2_fusion.py`: `VERDICT: PASS` (live hybrid ranker=1 on startpos/ruy-lopez, tactical ranker=0 + `syz=1` mate floor, schema PASS, SF19 SPRT smoke 14.6s `['0-1','1/2-1/2']`).
- `tests/test_m3_pipeline.py`: `VERDICT: PASS` (70 positions, 24 labeled, Syzygy manifest 290 files, H: staging verified).

---

## 4. Kaggle CUDA Status & Next Steps

- Kernel `frmaxxen/lc0-cuda-build-test` pushed successfully under `frmaxxen` (Kaggle v2 API), but remained `QUEUED` for over 30 minutes (90 polls); extended 2-hour watcher active (`scripts/kaggle_watch_lc0.py`, task-1258). No build result yet; if GPU queue remains blocked, a user check of Kaggle account GPU verification/quota is needed.
- Local M4 is complete and deployment-safe; M5 (full SPRT vs SF19/Lc0, ablation flywheel, BT4 CUDA label pass) proceeds with the next 3,000-position batch already generated (`stage/positions/m4_positions_3000.jsonl`) and awaits CUDA Lc0 availability for strong-parent strength claims.
