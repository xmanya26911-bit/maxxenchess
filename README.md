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

## SF-Only Quick Start (M7)

The final M7 SF-only profile runs internal official Stockfish `dev-20261229-8af363cd` (4T/512 MB, MultiPV=1, 5-piece Syzygy) through MAXXEN's fusion path with Lc0 disabled and the ranker off (`w_sf=1.00, w_lc0=0.00`), no GPU required.

```powershell
# 1) Download, SHA-256 verify, extract and UCI-check Stockfish dev into engines/stockfish-dev/
python D:\MAXXENCHESS\scripts\fetch_stockfish_dev.py

# 2) Build and run MAXXEN SF-only (UCI engine: build\maxxen-1.0.0.exe --config config\maxxen_sf_dev.toml)
. D:\MAXXENCHESS\scripts\env.ps1
cmake --build D:\MAXXENCHESS\build
# Optional SF19-only baseline (internal SF19 + ranker + Syzygy):
#   build\maxxen-1.0.0.exe --config config\maxxen_sf.toml
```

- Linux: `python3 scripts/fetch_stockfish_dev.py` installs `engines/stockfish-dev/stockfish` (chmod +x) after verifying the official `stockfish-linux-x86-64-universal.tar.gz` (current SHA-256 is pinned in `scripts/fetch_stockfish_dev.py` / `config/stockfish_dev.lock.json` and kept up to date by GitHub Actions); set `engines.stockfish.path = "engines/stockfish-dev/stockfish"` in `config/maxxen_sf_dev.toml` (or pass a host-edited copy).
- The fetch script only writes under `engines/stockfish-dev/` and never modifies the pinned `engines/stockfish-19/` binary. `config/maxxen.toml` and `config/maxxen_gpu.toml` remain the protected M4/M6 hybrid profiles.

## Triumvirate Quick Start (M8)

The M8 Triumvirate profile combines official Stockfish `dev-20261229-8af363cd` (2T/512 MB) and official **Triumviratus 9.0** (2T/512 MB) on 4 CPU threads total, with 5-piece Syzygy root fusion, Lc0 disabled and the old Lc0-trained ranker disabled (`fusion.mode = "triumvirate"`).

```powershell
# 1) Fetch pinned Stockfish dev + Triumviratus 9.0 (SHA-256 + UCI verified; Linux variants auto-selected by CPU flags)
python D:\MAXXENCHESS\scripts\fetch_stockfish_dev.py
python D:\MAXXENCHESS\scripts\fetch_triumviratus.py

# 2) Build and run MAXXEN-Triumvirate (optional explicit profile):
#    build\maxxen-1.0.0.exe --config config\maxxen_triumvirate.toml
#    Auto thread-budget profile (Option B, SF-latest-only base; Triumviratus never enabled by auto):
#    build\maxxen-1.0.0.exe --config config\maxxen_auto.toml --thread-budget 4   (SF dev only, 4T MPV1, hybrid)
#    build\maxxen-1.0.0.exe --config config\maxxen_auto.toml --thread-budget 8   (SF dev only, 8T MPV1, hybrid)
#    (Linux: point engines.stockfish.path / engines.triumviratus.path at the Linux binaries or use
#     scripts/run_sprt.py --internal-sf-exe ... --internal-tri-exe ...)
```

- `scripts/fetch_triumviratus.py` verifies the official Tors3/Triumviratus v9.0 assets (`Triumviratus_9.0_windows_universal.exe` SHA `00c46e5d...`; Linux `avx512` `a0266b06...`, `avx2` `5eabe7a5...`, `avx2-nopext` `8619b163...`, `sse41` `f0d12714...`) and refuses to touch Stockfish directories. Triumviratus binaries embed the `nn-lex-hortensia.nnue` network.
- `scripts/run_sprt.py` adds `--matchup maxxen_vs_tri` / `maxxen_vs_opp`, `--opp-exe`, `--opp-name`, `--opp-file`, `--internal-tri-exe`, `--tri-threads`, `--tri-hash`, `--tri-multipv`, `--tri-move-overhead-ms`, `--tri-eval-file` for fair MAXXEN-Triumvirate vs Stockfish dev / Triumviratus SPRT matches.
- **Automatic thread-budget profile (Option B, `config/maxxen_auto.toml`, `--thread-budget N` / `MAXXEN_THREAD_BUDGET`):** with `auto_thread_profile=true`, MAXXEN always runs **Stockfish latest only** in SF-only hybrid mode (`fusion.mode="hybrid"`, Triumviratus/Lc0/ranker off). A budget < `auto_8t_min_threads` (8) runs `stockfish.threads = min(auto_sf_4t_threads, budget)` (4→4T, 2→2T) with `stockfish.multipv = auto_sf_multipv` (1); a budget ≥ 8 (e.g. 8 or 12) runs `stockfish.threads = auto_sf_8t_threads` (8T) with MultiPV 1. Runtime budget resolution is CLI `--thread-budget N` > env `MAXXEN_THREAD_BUDGET` > hardware concurrency (min 1), logged to stderr as `auto_thread_profile budget=<B> branch=sf_only sf_threads=<T> mpv=1 tri=off mode=hybrid`. Triumviratus support stays optional (`config/maxxen_triumvirate.toml`, `fusion.mode="triumvirate"`) and is never enabled by the auto profile.
- **Honest status:** M8 integration, unit tests, fetch tooling and local smoke are complete. M8 8-game/arm pilot was provisional negative/neutral for the 2T+2T SF+Triumviratus split (a1 Maxxen-Triumvirate 2T+2T vs SF dev 0W/4D/4L, LLR -0.3247; a2 vs Tri 9.0 2W/2D/4L, LLR -0.0849; a3 SF-only 4T vs Tri 9.0 3W/4D/1L, LLR +0.1080; a4 wrapper SF dev 4T vs SF dev 4T 2W/5D/1L, LLR +0.0605), and **no strength claim is made over latest Stockfish dev or Triumviratus 9.0**. M7 SF-only vs Stockfish 19 remains +63.88 Elo / LLR +3.342 (different Stockfish versions, equal 4T/512, 1 s/move UHO-200, disclosed). The auto 8T branch is resource-asymmetric (8T Maxxen vs 4T opponent) and must be disclosed separately. See [M8 Report](docs/M8_REPORT.md).

## Automatic Stockfish Updates (GitHub Actions)

MAXXEN tracks new official Stockfish releases automatically — no manual pin edits needed:

- **Workflow:** [`.github/workflows/stockfish-auto-update.yml`](.github/workflows/stockfish-auto-update.yml) runs every 6 hours (`cron: "23 */6 * * *"`), on manual **Actions → Stockfish Auto-Update → Run workflow** (optional `dry_run` checkbox), and on pushes touching the updater/fetch script/tests.
- **What it does:** `scripts/update_stockfish_dev.py` queries the official `official-stockfish/Stockfish` releases API, picks the newest non-draft release with both universal x86-64 assets (`stockfish-windows-x86-64-universal.zip` and `stockfish-linux-x86-64-universal.tar.gz`), downloads and verifies archive SHA-256 (including GitHub asset digest), extracts both binaries and records their SHA-256s, probes the Linux binary UCI identity, then updates `scripts/fetch_stockfish_dev.py` (AUTO-PIN block) and `config/stockfish_dev.lock.json`. If anything changed, the workflow commits and pushes with `github-actions[bot]` (`chore(stockfish): auto-update to <tag> [skip ci]`).
- **Requirement:** repository Actions must be enabled; the workflow uses the built-in `GITHUB_TOKEN` with `permissions: contents: write` (already declared in the YAML). If `main` is branch-protected, allow the Actions bot or convert the final step to a PR.
- **After an auto-update:** run `python scripts/fetch_stockfish_dev.py` locally to install the newly pinned Stockfish binary into `engines/stockfish-dev/` (`config/maxxen_auto.toml` and `config/maxxen_sf_dev.toml` already point there). Historical M7/M8 report sections document the versions tested at the time; the live pin is always `config/stockfish_dev.lock.json`.
- Quick local check without downloading: `python scripts/update_stockfish_dev.py --check` (prints current/latest tag and `STATUS=up_to_date|update_available`).

## Documentation

- [MAXXEN 1.0.0 Master Engineering Plan](docs/MAXXEN_1.0.0_PLAN.md)
- [M0 Environment & Baselines Report](docs/M0_REPORT.md)
- [M1 Level 1 Orchestrator Report](docs/M1_REPORT.md)
- [M2 Level 2 Fusion Layer Report](docs/M2_REPORT.md)
- [M3 Data Lake, Syzygy & Oracle Pipeline Report](docs/M3_REPORT.md)
- [M4 Level 3 Ranker, Feature v2 & Syzygy Report](docs/M4_REPORT.md)
- [M5 Flywheel, Tuning, BT4 CUDA & SPRT Report](docs/M5_REPORT.md)
- [M6 Deep BT4 CUDA Labeling, Deep-Ranker, GPU SPRT v4 & Profile B Release Report](docs/M6_REPORT.md)
- [M7 SF-Only Pivot, SF dev-20261229 CPU SPRT & Final SF-Only Profile Report](docs/M7_REPORT.md)
- [M8 Triumviratus 9.0 Integration, `triumvirate` Fusion Mode & Local Verification Report](docs/M8_REPORT.md)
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

## M7 Status & Artifacts

- **SF-only pivot:** MAXXEN core now supports removing Leela/Lc0 from active play (`engines.lc0.enabled = false`, `fusion.mode = "hybrid"` so fusion telemetry/ranker/Syzygy stay active with `w_sf=1.00, w_lc0=0.00` and no Lc0 process/GPU). Added `config/maxxen_sf.toml` (SF19-only baseline), `config/maxxen_sf_dev.toml` (final SF-only release profile: internal official Stockfish `dev-20261229-8af363cd` 4T/512 MB MPV1 MO30, 5-piece Syzygy, ranker off), `scripts/fetch_stockfish_dev.py` (pinned asset download + SHA-256 + UCI check), and `scripts/run_sprt.py` options `--internal-sf-exe`, `--sf-eval-file`, `--sf-only`/`--no-lc0-enabled`, `--opp-syzygy-dir`.
- **Chosen SF-only profile:** internal official `Stockfish dev-20261229-8af363cd` 4T/512 MB MPV1 + 5-piece Syzygy (Maxxen root fusion), ranker OFF, Lc0 OFF. Local paired 40g comparison (same slices s0..s16) favored MPV1+Syzygy (14W/21D/5L, +79.53 Elo, LLR +0.544) over MPV3+mp1raw+Syzygy (14W/14D/12L, +17.39, LLR +0.062); dedicated SF-only ranker evaluation showed no meaningful uplift over SF top-1+Syzygy and was not promoted.
- **CPU-only SF-dev vs SF19 SPRT (disclosure: internal official Stockfish dev-20261229-8af363cd vs opponent Stockfish 19; equal 4T/512 MB MPV1, ranker/Syzygy off in Kaggle kernels):** v13 64 g main arm 21W/36D/7L (60.94%, +77.25 Elo, LLR +0.937); v14 96 g main arm 37W/37D/22L (57.81%, +54.74 Elo, LLR +0.648); v15 96 g main arm 35W/41D/20L (57.81%, +54.74 Elo, LLR +0.697); v16 96 g main arm 32W/52D/12L (60.42%, +73.46 Elo, LLR +1.256); **final pooled v13..v16 main dev-eq 352 g crossed the +2.944 SPRT upper bound: 125W/166D/61L (59.09%, +63.88 Elo CI95 [+37.74,+90.76], CuteChess BayesElo LLR +3.3415)**; v12 pure + v13..v16 main 360 g 127W/170D/63L LLR +3.3330. Wrapper control SF19-vs-SF19 112 g (v13..v16) = 30W/57D/25L (52.23%, LLR +0.197); v12..v16 120 g = 31W/60D/29L (50.83%, LLR +0.014). **Scope:** the +2.944 crossing applies only to this documented equal-resource 1 s/move UHO-200 profile comparing internal official SF dev-20261229-8af363cd vs opponent SF19 (different versions; no Syzygy on either side; not full LTC, not vs full-strength Leela). Full tables, slice coverage, local 5-piece Syzygy arm (160 g: 50W/77D/33L, +37.05 Elo CI95 [-1.56,+76.60], LLR +0.824, CI includes 0 → directional only), negative SF-only ranker result and caveats are in [M7 Report](docs/M7_REPORT.md).
- **Protected profiles unchanged:** `config/maxxen.toml`, `config/maxxen_gpu.toml`, `config/baselines.lock`, `models/maxxen1.0.0.ranker`, and `models/maxxen1.0.0.deep_bt4.ranker` are untouched.

## M8 Status & Artifacts

- **Triumviratus 9.0 integration:** MAXXEN 1.0.0 now supports a third UCI engine (`[engines.triumviratus]`, disabled by default for backwards compatibility) and a new `fusion.mode = "triumvirate"` (SF + Triumviratus + optional Lc0, weighted expected-score fusion with phase weights, missing penalty, agreement bonus, mate/floor gates, Syzygy override, optional `use_tri_wdl`, and old Lc0-trained ranker gated off unless `tri_ranker_compat=true`). Telemetry and CandidateRecord v1 JSONL gain additive `w_tri`/`tri`/`tri_*`/`in_tri` fields while existing hybrid/single outputs stay unchanged.
- **Profiles & tooling:** `config/maxxen_triumvirate.toml` (SF dev 2T/512 MPV2 + Triumviratus 9.0 2T/512 MPV2, Lc0/ranker off, 5-piece Syzygy, mode `triumvirate`); `scripts/fetch_triumviratus.py` (pinned v9.0 SHA-256 + UCI check for Windows/Linux variants); `scripts/run_sprt.py` generic opponent flags (`--matchup maxxen_vs_tri`/`maxxen_vs_opp`, `--opp-exe`, `--opp-name`, `--opp-file`, `--internal-tri-exe`, `--tri-*`).
- **Auto thread-budget profile (Option B, SF-latest-only base):** `config/maxxen_auto.toml` + `--thread-budget N` / `MAXXEN_THREAD_BUDGET` / hardware concurrency; `[engine]` keys `auto_thread_profile`, `auto_8t_min_threads` (8), `auto_sf_4t_threads` (4), `auto_sf_8t_threads` (8), `auto_sf_multipv` (1). Budget < 8 runs SF dev only `min(4, budget)`T MPV1 hybrid; budget >= 8 runs SF dev only 8T MPV1 hybrid; Triumviratus/Lc0/ranker are always disabled by auto (`branch=sf_only ... tri=off mode=hybrid` on stderr). `scripts/run_sprt.py --thread-budget N` records SF-only dry-run metadata; non-auto configs unchanged.
- **Verification:** `maxxen_config_uci_tests.exe` PASS; `maxxen_fusion_tests.exe` + `maxxen_supervisor_tests.exe` PASS (mock SF+Tri parallel search, handshake tolerance for Tri `info string` lines, Tri crash fallback, additive JSONL); `test_run_sprt_config.py` / `test_run_sprt_llr.py` PASS; M1 7/7, M2 4/4, M4 `--skip-match` PASS; live smoke `M8_TRIUMVIRATE_LOCAL_SMOKE_PASS` (startpos + endgame Syzygy + 2-game CuteChess `maxxen_vs_tri`, 0 schema errors) and `M8_AUTO_THREAD_PROFILE_SMOKE_PASS` (SF-only 4T/8T/2T branches, no Triumviratus child). **Honest M8 pilot outcome (not a strength claim):** 8 games/arm provisional: a1 Maxxen-Triumvirate 2T+2T vs SF dev 0W/4D/4L (-190.85 Elo, LLR -0.3247); a2 vs Tri 9.0 2W/2D/4L (-88.74, LLR -0.0849); a3 SF-only 4T vs Tri 9.0 3W/4D/1L (+88.74, LLR +0.1080); a4 wrapper SF dev 4T vs SF dev 4T 2W/5D/1L (+43.66, LLR +0.0605) — provisional negative/neutral for the 2T+2T split, no strength claim over latest SF dev or Triumviratus 9.0; M7 SF-only vs SF19 +63.88 Elo LLR +3.342 (different SF versions, disclosed). See [M8 Report](docs/M8_REPORT.md).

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
python D:\MAXXENCHESS\tests\test_update_stockfish_dev.py
```
