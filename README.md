# MAXXEN 1.0.0

Hybrid chess engine system (`Stockfish 19` + `Lc0` + `MaxxenRanker`) built in C++20.

## Locked Architecture

- **Engine:** `maxxen-1.0.0` — single UCI engine playable in Arena / CuteChess.
- **Level 1:** C++20 process supervisor + UCI bridge for independently updateable `stockfish-19` and `lc0` binaries.
- **Level 2:** Fusion layer — MultiPV candidate merge, eval normalization, disagreement detector, position routing, 5-piece Syzygy, opening book, JSONL candidate logger.
- **Level 3:** `MaxxenRanker` trained candidate-ranking model (`models/maxxen1.0.0.ranker`) fed by disagreement/oracle-Q data lake.
- **All three levels ship in 1.0.0.** No artificial 2.0.0 dependency; engines and ranker weights stay independently swappable.

## Storage Topology

| Location | Role |
|---|---|
| `D:\MAXXENCHESS\` | Local execution environment (source, build, engines, tools, bench, stage) — NTFS, 785+ GB free |
| `H:\MAXXENCHESS\` | MAXXEN Data Lake (6.5 TB quota, FUSE-rclone / HF Storage) — authoritative cold datasets, baselines, models, manifests |
| GitHub (Free) | Source code, CI, immutable release management (no bulk data) |
| Kaggle GPUs | Lc0 CUDA matches, high-visit labeling, `MaxxenRanker` training (~30 h/wk free quota) |

## Quick Start (M0 Scaffold)

```powershell
# Load portable toolchain path (after toolchain extraction)
. D:\MAXXENCHESS\scripts\env.ps1

# Configure & build C++20 stub
cmake -S D:\MAXXENCHESS -B D:\MAXXENCHESS\build -G Ninja
cmake --build D:\MAXXENCHESS\build

# Stage any artifact to H: data lake with SHA-256 manifest
python D:\MAXXENCHESS\scripts\lake_sync.py --src <local-file> --relative-dst <tier/path> --dataset-id <id> --tier <tier>
```

## Documentation

- [MAXXEN 1.0.0 Master Engineering Plan](docs/MAXXEN_1.0.0_PLAN.md)
- [M0 Environment & Baselines Report](docs/M0_REPORT.md)
- [M1 Level 1 Orchestrator Report](docs/M1_REPORT.md)
- [M2 Level 2 Fusion Layer Report](docs/M2_REPORT.md)
- [M3 Data Lake, Syzygy & Oracle Pipeline Report](docs/M3_REPORT.md)
- [M4 Level 3 Ranker, Feature v2 & Syzygy Report](docs/M4_REPORT.md)
- [M5 Flywheel, Tuning, BT4 CUDA & SPRT Report](docs/M5_REPORT.md)
- [M6 Deep BT4 CUDA Labeling, Deep-Ranker, GPU SPRT v4 & Profile B Release Report](docs/M6_REPORT.md)
- [Baseline Lockfile](config/baselines.lock)
- [GitHub Repository](https://github.com/xmanya26911-bit/maxxenchess)

## M5 Status & Artifacts

- **CUDA Lc0 & BT4 labeling:** Pinned Lc0 (`fbe586b6...`) CUDA/ONNX Runtime build and BT4-it332 (`e6ada9d6...`) verified on Kaggle T4; BT4 CUDA MultiPV labeling shards archived (`oracle_q_m4run01_3000_bt4` 2,988 records, `oracle_q_seed1000_bt4` 998 records; shallow-depth caveat documented in [M5 Report](docs/M5_REPORT.md)).
- **Ranker & tuning:** Flywheel round, val-only fusion grid, affine logit calibration, and BT4 retraining experiments completed; deployed `models/maxxen1.0.0.ranker` (`4c5e99a1...`) and `config/maxxen.toml` defaults (`weight_ranker=0.25`, `confidence_fallback_threshold=0.25`) held, with candidates archived under `models/candidates/` and `H:`.
- **SPRT suite:** Linux smoke, local Windows ablation, Kaggle CPU baseline/stockfish-only matches, and Kaggle T4 GPU matches (`onnx-cuda` and `cuda-fp16`, including the `MiniBatchSize`→`MinibatchSize` UCI option fix) completed; all SPRT LLRs inside `[-2.944, +2.944]` (inconclusive — no parent-beating strength claim).
- **Data lake:** 110 SHA-256 verified manifests on `H:\MAXXENCHESS\manifests\` (76 M5: 34 `ranker-m5-*`, 3 `labeled-oracle-q-m5-*`, 39 `sprt-m5-*`).

## M6 Status & Artifacts

- **Deep-BT4 CUDA labeling:** Single-context `cuda-fp16` Lc0 (1,000 ms/move, Threads=2, MinibatchSize=16, MultiPV=3) on Kaggle T4 produced deep BT4 shards `oracle_q_m4run01_3000_bt4_deep.jsonl.gz` (2,988 records, median 315 visits, depth ≥5 55.7%), `oracle_q_seed1000_bt4_deep.jsonl.gz` (998 records, median 305 visits, depth ≥5 58.2%), and round-2 `oracle_q_m6round02_3000_bt4_deep.jsonl.gz` (2,991 records, median 337 visits, depth ≥5 54.96%, SHA `8093e141...`). Details/caveats in [M6 Report](docs/M6_REPORT.md).
- **Round-2 unseen-batch validation (#156/#158):** zero-shot promoted `ced993d2` on unseen round-2 deep test: blended `0.001015` / pure `0.000878` vs SF top-1 `0.001146` / Level-2 `0.001517`; all-3 combined test `0.001753`/`0.001848` vs M4 `0.002497`/`0.002690`. 18 retrained candidates on 3 combined deep rounds none beat `ced993d2` (`best_improved_name=None`) → Profile B model unchanged (`models/candidates/m6_round2_report.json`, archived H: `ranker-m6-round2-report`).
- **Deep-BT4 ranker & Profile B promotion:** `models/candidates/m6_deep_comb_h48_mse05_wd005_cal.ranker` (SHA `ced993d2...`, 34,856 B; H: `models/releases/m6_maxxen1.0.0_deep_bt4.ranker`) beats M4/SF/deep Level-2 on deep combined test (`0.002358` blended / `0.002643` pure vs M4 `0.003858`) and **regresses T1 CPU** (`0.004606` vs `0.003380`), so it is promoted as a **GPU/CUDA-only profile**: `models/maxxen1.0.0.deep_bt4.ranker` + `config/maxxen_gpu.toml` (`cuda-fp16`, BT4 weights, Threads=2, MPV=3, `minibatch_size=16`, `ready_timeout_ms=240000`, `search_grace_ms=25000`, deep ranker `w=0.25`/`thr=0.25`; SHA `52f9af1a...`).
- **Default CPU-T1 profile unchanged:** `models/maxxen1.0.0.ranker` remains M4 (`4c5e99a1...`) and `config/maxxen.toml` is untouched. `config/baselines.lock` (11,356 B, SHA `ace8c5ee...`) locks both `ranker` (M4) and `ranker_gpu` (deep `ced993d2...`).
- **GPU SPRT v4 (Kaggle T4, st=1.0, UHO-200):** Maxxen hybrid with deep ranker + internal `minibatch_size=16` vs Lc0CUDA `cuda-fp16` 16 games: 6W/8D/2L (score 0.625, Elo est +88.74, SPRT LLR `0.226`); vs SF19 hybrid 8 games: 1W/5D/2L (LLR `-0.0795`); ranker ablation 4 games: 1W/3D/0L (LLR `0.0818`); internal minibatch probe: 16/auto = 207 visits/depth 6 vs 112 visits/depth 5 at 1 (+84.8%). **All LLRs inside `[-2.944, +2.944]` — inconclusive; no strength or parent-beating claim.**
- **Data lake:** 170 SHA-256 verified manifests on `H:\MAXXENCHESS\manifests\` (34 pre-M5 + 2 docs + 76 M5 + 58 M6 including 7 Profile B release manifests, 16 GPU v4 `sprt-m6-*` manifests, round-2 shard/result/log, `ranker-m6-round2-report`, and `docs-m6-report`).
- **Release tag:** `v1.0.0` points to commit `f05f845` (M6 deep-BT4 GPU profile, GPU SPRT v4, release locks & M6 report); round-2 validation is a post-tag docs addendum on `main`.

## Verification

```powershell
python D:\MAXXENCHESS\tests\test_m1_uci.py
python D:\MAXXENCHESS\tests\test_m2_fusion.py
python D:\MAXXENCHESS\tests\test_m3_pipeline.py
python D:\MAXXENCHESS\tests\test_m4_ranker.py
python D:\MAXXENCHESS\tests\test_ranker_parity.py --model D:\MAXXENCHESS\models\maxxen1.0.0.ranker --data D:\MAXXENCHESS\stage\labeled\oracle_q_seed1000_v2.jsonl.gz
python D:\MAXXENCHESS\tests\test_m4_end_to_end.py
& D:\MAXXENCHESS\build\maxxen_fusion_tests.exe
python D:\MAXXENCHESS\scripts\validate_oracle_record.py D:\MAXXENCHESS\stage\labeled\oracle_q_m4run01_3000_bt4.jsonl.gz
python D:\MAXXENCHESS\scripts\lake_sync.py --verify-manifest H:\MAXXENCHESS\manifests\labeled-oracle-q-m5-m4run01-3000-bt4.json
# M6 checks: deep-BT4 GPU ranker parity/eval, default M4 end-to-end, GPU profile UCI load, release/lock manifests
python D:\MAXXENCHESS\tests\test_ranker_parity.py --model D:\MAXXENCHESS\models\maxxen1.0.0.deep_bt4.ranker --data D:\MAXXENCHESS\stage\labeled\oracle_q_m4run01_3000_bt4_deep.jsonl.gz --limit 80
python D:\MAXXENCHESS\scripts\eval_ranker.py --model D:\MAXXENCHESS\models\maxxen1.0.0.deep_bt4.ranker --data D:\MAXXENCHESS\stage\labeled\oracle_q_m4run01_3000_bt4_deep.jsonl.gz D:\MAXXENCHESS\stage\labeled\oracle_q_seed1000_bt4_deep.jsonl.gz --split test --blend-weight 0.25 --threshold 0.25
python D:\MAXXENCHESS\tests\test_m4_end_to_end.py --skip-match
# GPU profile UCI check (send uci/isready/quit; expect uciok/readyok and `maxxen1.0.0.deep_bt4.ranker weight=0.250000` on stderr):
# "uci`nisready`nquit" | & D:\MAXXENCHESS\build\maxxen-1.0.0.exe --config D:\MAXXENCHESS\config\maxxen_gpu.toml
python D:\MAXXENCHESS\scripts\lake_sync.py --verify-manifest H:\MAXXENCHESS\manifests\ranker-m6-deep-bt4-release.json
python D:\MAXXENCHESS\scripts\lake_sync.py --verify-manifest H:\MAXXENCHESS\manifests\baseline-lock-m6.json
```
