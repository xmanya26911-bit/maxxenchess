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
- [Baseline Lockfile](config/baselines.lock)
- [GitHub Repository](https://github.com/xmanya26911-bit/maxxenchess)

## M5 Status & Artifacts

- **CUDA Lc0 & BT4 labeling:** Pinned Lc0 (`fbe586b6...`) CUDA/ONNX Runtime build and BT4-it332 (`e6ada9d6...`) verified on Kaggle T4; BT4 CUDA MultiPV labeling shards archived (`oracle_q_m4run01_3000_bt4` 2,988 records, `oracle_q_seed1000_bt4` 998 records; shallow-depth caveat documented in [M5 Report](docs/M5_REPORT.md)).
- **Ranker & tuning:** Flywheel round, val-only fusion grid, affine logit calibration, and BT4 retraining experiments completed; deployed `models/maxxen1.0.0.ranker` (`4c5e99a1...`) and `config/maxxen.toml` defaults (`weight_ranker=0.25`, `confidence_fallback_threshold=0.25`) held, with candidates archived under `models/candidates/` and `H:`.
- **SPRT suite:** Linux smoke, local Windows ablation, Kaggle CPU baseline/stockfish-only matches, and Kaggle T4 GPU matches (`onnx-cuda` and `cuda-fp16`, including the `MiniBatchSize`→`MinibatchSize` UCI option fix) completed; all SPRT LLRs inside `[-2.944, +2.944]` (inconclusive — no parent-beating strength claim).
- **Data lake:** 110 SHA-256 verified manifests on `H:\MAXXENCHESS\manifests\` (76 M5: 34 `ranker-m5-*`, 3 `labeled-oracle-q-m5-*`, 39 `sprt-m5-*`).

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
```
