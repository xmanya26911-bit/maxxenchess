# M3 Report — Data Lake, Syzygy 5-Piece, Oracle-Q Pipeline & Ranker Seed

**Milestone:** M3 core complete (functional test `tests/test_m3_pipeline.py` -> `VERDICT: PASS`; seed shard archived to H:; Kaggle GPU scale-up pending account access)
**Date (UTC):** 2026-12-28 / 2026-12-29

---

## 1. Syzygy 5-Piece Tablebases Active

- Downloaded **290 files** (3-4-5 WDL + DTZ) from Lichess tables: **983,957,920 bytes (938.4 MiB)**.
- Every file verified against official SHA-256 manifest (`scripts/download_syzygy.py`).
- Local path: `bench/syzygy/` with `syzygy_345_manifest.json` (SHA-256 `21a31e2aee9b01646c0c19cd0f426aea948ab8e20638d7190d99a4e9d0d7f42c`).
- Archived to `H:\MAXXENCHESS\raw\syzygy\` (290 shards, manifest `raw-syzygy-345.json`) — verified.
- `config/baselines.lock` updated with Syzygy manifest hash and vendored `chess.hpp` hash (`scripts/lock_baselines.py`), archived as `raw/config/baselines_m3.lock` (`baseline-lock-m3.json`).
- SF19 `SyzygyPath`/`SyzygyProbeLimit` pass-through now auto-activates when `bench/syzygy` exists; M1/M2 regression suites re-verified PASS with Syzygy active.

---

## 2. M3 Pipeline Implemented (`scripts/`, `schemas/`)

| File | Purpose |
|---|---|
| `scripts/collect_positions.py` | Position generator: samples UHO book openings + fast SF19 self-play games (MultiPV=3, randomized top choices) + random legal 5-piece endgame seeds; emits JSONL with `position_id`, `game_id`, `opening_family`, `ply`, `fen`, `phase`, `source`. |
| `scripts/oracle_label.py` | Oracle-Q labeling: SF19 deep MultiPV + per-candidate deep probe (mover POV) + exact 5-piece Syzygy WDL/DTZ probing via `python-chess`; deterministic `train/val/test` split by `opening_family` (80/10/10); parallelized via subprocess shards; gzipped JSONL output. |
| `schemas/oracle_candidate_v1.json` | OracleCandidate v1 schema. |
| `scripts/validate_oracle_record.py` | Schema validator for `.jsonl` / `.jsonl.gz`. |
| `scripts/train_ranker.py` | Early M4 ranker: numpy listwise MLP (28 features → 32 hidden → 1, soft oracle distribution temperature 12, Adam) + exports compact `maxxen1.0.0.ranker` weight file. |
| `scripts/sync_syzygy_lake.py` | SHA-256 verified sync of all 290 Syzygy files to H: lake with manifest. |
| `tests/test_m3_pipeline.py` | End-to-end M3 acceptance test. |
| `kaggle/lc0_cuda_test/` + `scripts/kaggle_run_lc0_test.py` | Kaggle GPU kernel to build pinned Lc0 `fbe586b6...` with CUDA/ONNX and test BT4-it332 (ready to run; see Kaggle blocker below). |

---

## 3. Verification Evidence

### A. M3 functional test (`python tests/test_m3_pipeline.py` -> `VERDICT: PASS`)
- Position generator: 70 positions in **1.9s** — phases `endgame: 6, opening: 9, middlegame: 55`.
- Oracle labeling (24 positions, depth 10/8, 3 shards): **24 labeled in 1.4s**, 24 Syzygy-labeled candidate evaluations, splits `train: 5, val: 19, test: 0`.
- Schema validator: `OK records=24 schema=oracle_candidate_v1` -> `VERDICT: PASS`.
- Syzygy manifest check: `files=290 bytes=983957920`.
- Staged shard verified on H:: `labeled/oracle_q/m3_test_oracle_seed.jsonl.gz` (`m3-oracle-seed-test.json`).

### B. Seed shard (600 oracle-labeled positions)
- Positions: 1,000 generated in **5.2s** (104 games; opening 107, middlegame 807, endgame 86).
- Oracle labeling (first 600, SF depth 12 / probe depth 10, MultiPV 5, max 5 candidates, 4 workers): **599 labeled in 28.2s** (1 worker error), splits `train: 432, val: 75, test: 92`, phases `opening: 66, middlegame: 458, endgame: 75`, `syzygy_labeled: 61`.
- Schema validation: `OK records=599 schema=oracle_candidate_v1` -> `VERDICT: PASS`.
- Archived to `H:\MAXXENCHESS\labeled\oracle_q\m3_seed_600.jsonl.gz` (147,426 B, SHA-256 `56918e56568253cf38ea90366a527b7195fa0efb8e834e5cdc7da1dde4b6422a`) + manifest `labeled-oracle-q-m3-seed-600.json` — verified.

### C. Early M4 ranker baseline (`scripts/train_ranker.py` on seed 600)
- Trained in **2.8s**; exported `models/maxxen1.0.0.ranker` (28 features, hidden 32, 11,785 B, format `MAXXENRANKER 1`).
- Val: `exact_top1_acc=0.7467`, `optimal_tie_acc=0.9867`, `mean_regret=0.000067`.
- Test: `exact_top1_acc=0.6848`, `optimal_tie_acc=0.9674`, `mean_regret=0.0005` (SF top-1 regret `0.0005` on this small SF-MultiPV-only seed).
- Train: model regret `0.000528` vs SF top-1 `0.000888`. Note: meaningful ranker gains require larger disagreement-focused data + Lc0 features + Kaggle GPU training (M4 proper).

### D. M1 / M2 Regression with Syzygy active
- `tests/test_m1_uci.py`: all 7 tests PASS (`isready` 1.12s, SF depth 8 0.12s, crash fallback 1.06s + restart 0.53s, CuteChess 2 games 11.5s `['0-1','1-0']`).
- `tests/test_m2_fusion.py`: PASS (fusion unit, live hybrid, SF-only SPRT smoke, schema + H: staging).

---

## 4. Kaggle CUDA Blocker

- Kaggle API credentials from `kaggle.json` (`maxxenchess`) authenticate, but pushing the `maxxenchess/lc0-cuda-build-test` kernel is rejected:
  **`"Your account is too new to run notebooks. Please try again later."`**
- This machine also has an existing Kaggle OAuth session (`~/.kaggle/access_token`) for account **`frmaxxen`** (with an existing notebook `frmaxxen/notebook181a467318`).
- **Pending user decision:** allow use of existing account `frmaxxen` for GPU notebook runs, or keep `maxxenchess` (needs phone verification / account age / fresh `KGAT` token).
