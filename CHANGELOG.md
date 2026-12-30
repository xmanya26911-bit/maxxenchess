# Changelog

All notable changes to MAXXEN are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
Dates and times use UTC from the repository history (`git log`).

## [Unreleased]

_Nothing yet._

## [1.0.1] - 2026-12-30

**Release tag `v1.0.1`** marks the first tagged release containing the M7 SF-only profile, the M8 Triumviratus 9.0 integration and Option B SF-latest-only automatic thread profile, the monthly Stockfish auto-update workflow, repository CI/governance polish, and the master knowledge base. Historical tag `v1.0.0` remains at the M6 commit `f05f845`.

### Added

- **M7 SF-only release profile (`7c18bb3`, 2026-12-30):**
  - `config/maxxen_sf_dev.toml`: SF-only profile using official Stockfish dev `dev-20261229-8af363cd` (4T / 512 MB, MultiPV=1, Move Overhead=30 ms), 5-piece Syzygy root probing, Lc0 disabled, and ranker disabled.
  - `scripts/fetch_stockfish_dev.py`: downloads and SHA-256 verifies the official universal Windows/Linux Stockfish dev release, checks UCI identity, and refuses to modify `engines/stockfish-19/`.
  - `docs/M7_REPORT.md` and SF-only documentation.
- **M8 Triumviratus 9.0 integration (`5bced61`, 2026-12-30):**
  - Optional third engine `[engines.triumviratus]` (disabled by default) and new `fusion.mode = "triumvirate"` (SF + Triumviratus + optional Lc0; phase weights, missing penalty, agreement bonus, mate/floor gates, Syzygy root override, optional `use_tri_wdl`, ranker gated off unless `tri_ranker_compat=true`).
  - Supervisor parallel third-engine search with crash/hang fallback, tolerant handshake for Triumviratus `info string` startup lines, additive telemetry (`w_tri`, `tri`) and additive `CandidateRecord v1` JSONL tri fields (`tri_rank`, `tri_cp`, `tri_mate`, `tri_depth`, `tri_nodes`, `tri_wdl`, `tri_pv`, `tri_score`, `in_tri`, `weight_tri`, `tri_available`).
  - `config/maxxen_triumvirate.toml`, `scripts/fetch_triumviratus.py` (SHA-256 + UCI verified for Windows universal and Linux `avx512`/`avx2`/`avx2-nopext`/`sse41`), `run_sprt.py` matchups (`maxxen_vs_tri`, `maxxen_vs_opp`) and generic opponent/Tri flags, `tests/test_supervisor_tri.cpp`, and `docs/M8_REPORT.md`.
- **M8 Option B SF-latest-only automatic thread-budget profile (`5e5af41`, 2026-12-30):**
  - `config/maxxen_auto.toml` and `[engine]` keys (`auto_thread_profile`, `auto_8t_min_threads`, `auto_sf_4t_threads`, `auto_sf_8t_threads`, `auto_sf_multipv`).
  - Runtime budget resolution (`--thread-budget N` > `MAXXEN_THREAD_BUDGET` > `std::thread::hardware_concurrency()`, minimum 1): budgets < 8 run SF dev only (`sf_threads = min(4, budget)`, MultiPV=1, hybrid), budgets >= 8 run SF dev only (8T, MultiPV=1, hybrid). Triumviratus, Lc0, and ranker are always disabled by the auto profile; explicit Triumviratus profiles remain separate.
  - `scripts/run_sprt.py --thread-budget` dry-run metadata and unit tests; live stderr line `[maxxen] auto_thread_profile budget=<B> branch=sf_only sf_threads=<T> mpv=1 tri=off mode=hybrid`.
- **Stockfish auto-update workflow (`5a5c653`, 2026-12-30):**
  - `.github/workflows/stockfish-auto-update.yml`, `scripts/update_stockfish_dev.py`, `config/stockfish_dev.lock.json`, and `tests/test_update_stockfish_dev.py` to check official Stockfish releases, verify Windows/Linux universal archive and binary SHA-256 hashes, probe Linux UCI identity, and update pin files.
- **Repository polish and governance (2026-12-30, v1.0.1):**
  - Added MIT `LICENSE`, `THIRD_PARTY_NOTICES.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md` (Contributor Covenant v2.1), `SECURITY.md`, `CITATION.cff`, `CHANGELOG.md`, `.gitattributes`, and `.editorconfig`.
  - Added GitHub Actions CI (`.github/workflows/ci.yml`: Ubuntu C++ build, headless tests, UCI auto-profile smoke; Python syntax/unit tests and pin manifest validation), Dependabot (`.github/dependabot.yml`, monthly GitHub Actions updates), issue templates (`.github/ISSUE_TEMPLATE/{bug_report.yml,feature_request.yml,config.yml}`), and PR template (`.github/pull_request_template.md`).
  - Updated `.gitignore` and README/knowledge-base documentation for the final 1.0.0 repository state.

### Changed

- **Stockfish auto-update schedule:** aligned from the initial 6-hour cron to a monthly ~30-day schedule (`23 6 1 * *`, 1st of month at 06:23 UTC, since cron cannot express an exact 30-day interval) during repository polish; manual `workflow_dispatch` with `dry_run` and path-triggered runs remain supported.
- **M7 SF-only core and SPRT tooling (pre-release commits on 2026-12-29):**
  - `5bfdacf`: added `config/maxxen_sf.toml`, explicit `[engines.stockfish]` Syzygy overrides, and `run_sprt.py` SF-only/Syzygy controls (`--sf-only`, `--no-lc0-enabled`, `--no-ranker`, `--opp-syzygy-dir`).
  - `73d4909`: added `run_sprt.py` `--internal-sf-exe`/`--sf-eval-file`, honored merge-config Stockfish path, and recorded disclosure fields.
- **M7 SF-only benchmark results (honest scope, 2026-12-30):**
  - Pooled v13..v16 main dev-equivalent arm vs Stockfish 19 (352 games, different Stockfish versions, equal 4T/512 MB MultiPV=1, 1 s/move, UHO-200 seed 20261229, Syzygy off both sides): **125W/166D/61L (59.09%), +63.88 Elo (CI95 [+37.74, +90.76]), CuteChess BayesElo LLR +3.3415** (crossed +2.944). Wrapper control v12..v16 (120 g, SF19 vs SF19) calibrated at 31W/60D/29L (50.83%, LLR +0.0144).
  - Local 160-game Syzygy arm (Maxxen-only 5-piece Syzygy vs opponent SF19 no-Syzygy, 50W/77D/33L): **+37.05 Elo (CI95 [-1.56, +76.60]), LLR +0.8238** - directional only (CI includes 0).
  - Dedicated SF-only ranker evaluation was negative (no meaningful improvement over SF top-1 + Syzygy; not promoted).
  - M7 v16 k1 completion addendum appended in `5bced61` (final 352 g / 360 g / 368 g pools).
- **M8 pilot outcome (provisional, 8 games/arm, not a strength claim, 2026-12-30):**
  - a1 Maxxen-Triumvirate 2T+2T MPV2 vs Stockfish dev 4T/512 MPV1: 0W/4D/4L, LLR -0.3247.
  - a2 Maxxen-Triumvirate 2T+2T MPV2 vs Triumviratus 9.0 4T/512 MPV1: 2W/2D/4L, LLR -0.0849.
  - a3 SF-dev-only 4T/512 MPV1 vs Triumviratus 9.0 4T/512 MPV1: 3W/4D/1L, LLR +0.1080.
  - a4 Wrapper control SF dev 4T/512 MPV1 vs SF dev 4T/512 MPV1: 2W/5D/1L, LLR +0.0605.
  - All |LLR| < 2.944; the 2T+2T split was provisionally negative/neutral, and **no strength claim is made over latest Stockfish dev or Triumviratus 9.0**. The 8T auto branch is resource-asymmetric (8T Maxxen vs 4T opponent) and must be disclosed separately.

### Fixed

- Fixed `MiniBatchSize` -> `MinibatchSize` Lc0 UCI option casing in M5 (`1956722`, 2026-12-28).
- Fixed `scripts/run_sprt.py` BayesElo SPRT LLR reproduction to match CuteChess 1.5.1 (`dfba97c`, 2026-12-29).
- Fixed engine clock-mode handling and early-stop controls (`dd50aa6`, 2026-12-29) and expanded POSIX process portability for Linux/Kaggle runs (`72b7bea`..`3ee3585`, 2026-12-28).
- Added opt-in SF MPV1 forcing-tactical and trust-penalty handling (`e5cb3db`, 2026-12-29) and Lc0 `MoveOverheadMs`/`SyzygyPath` wiring (`a4cd30b`, 2026-12-29).

### Security

- Added private vulnerability reporting policy in `SECURITY.md` (GitHub Security Advisories), SHA-256 verification guidelines, and no-secrets policy.

## [1.0.0] - 2026-12-29

Release tag `v1.0.0` points to commit `f05f845` (M6 release). MAXXEN 1.0.0
ships Levels 1, 2, and 3 in one release with independently updateable engines
and ranker weights.

### M0 - Environment, repo scaffold, and immutable baselines lock (`066bc63`, 2026-12-28)

- Initialized repository scaffold and cross-platform C++20 CMake build (`CMakeLists.txt`, `project(maxxen VERSION 1.0.0)`).
- Locked immutable baselines in `config/baselines.lock`: Stockfish 19 (`sf_19`, commit `edb0d9db...`, NNUE `nn-1a298aa575a0.nnue`), Lc0 pinned commit `fbe586b6...` / `v0.33.0-rc0` + BT4-it332 network + T1 smoke net, `UHO_Lichess_4852_v1.epd` opening book, and CuteChess CLI 1.5.1.
- Archived SHA-256 manifests and established portable toolchain environment (`scripts/env.ps1`, `scripts/validate_m0.py`, `scripts/lake_sync.py`).

### M1 - C++20 Level 1 UCI orchestrator (`78aea25`, 2026-12-28)

- Implemented process supervisor (`src/process.cpp`), `UciEngine` handshake/configuration, `EngineSupervisor`, and time manager.
- Added engine crash/hang recovery, primary-engine swap via UCI option, and config-driven engine swap without rebuild (`--config`).
- Added `tests/test_m1_uci.py` (7/7 checks including 2-game CuteChess match).

### M2 - Level 2 parallel fusion layer (`0d83317`, 2026-12-28)

- Vendored `third_party/chess/chess.hpp` (`Disservin/chess-library`, MIT) for FEN/position tracking, legality, and tactical flags.
- Implemented `fusion.cpp`: SF/Lc0 expected-score normalization, position classification (opening/middlegame/tactical/endgame), phase weights, mate safety floor, disagreement detection, and deterministic tie-breaking.
- Added `UCI_ShowWDL` parsing, `FusionMode` UCI option (`hybrid`/`single`/`stockfish_only`/`lc0_only`), and `DisagreementLogger` writing `CandidateRecord v1` JSONL validated by `schemas/candidate_record_v1.json`.
- Added `tests/test_fusion.cpp` and `tests/test_m2_fusion.py`.

### M3 - Data lake, 5-piece Syzygy, oracle-Q pipeline, and ranker seed (`513252b`, 2026-12-28)

- Downloaded and SHA-256 verified 290 files (3-4-5 WDL+DTZ, 983,957,920 bytes) into `bench/syzygy/` (`scripts/download_syzygy.py`).
- Added `SyzygyPath`/`SyzygyProbeLimit` pass-through, oracle-Q labeling pipeline, `schemas/oracle_candidate_v1.json`, and seed labeled shard.
- Added `tests/test_m3_pipeline.py`.

### M4 - Level 3 MaxxenRanker, feature v2, Fathom Syzygy, and hybrid match (`e050659`, 2026-12-28)

- Vendored `third_party/fathom/` (`jdart1/Fathom`, MIT, commit `c9c6fef...`) and added `src/syzygy.cpp` for 5-piece Syzygy root/non-root routing.
- Implemented `MaxxenRanker` (`MAXXENRANKER 2`, 49 features, hidden 24) inference, confidence fallback, and logit blending (`models/maxxen1.0.0.ranker`); integrated with `config/maxxen.toml`.
- Added SF19+Lc0 dataset pipeline, 998-record oracle dataset, Python/C++ parity test (`tests/test_ranker_parity.py`), and `tests/test_m4_ranker.py`, `tests/test_m4_end_to_end.py`.

### M5 - Flywheel, tuning, BT4 CUDA labeling, and SPRT suite (`1956722`, 2026-12-28; prep commits `72b7bea`..`3ee3585`)

- Added POSIX process portability, cross-platform `run_sprt.py`, Linux/Kaggle smoke, and Colab CUDA Lc0 notebook.
- Completed CUDA Lc0/BT4 labeling on Kaggle T4, fixed Lc0 `MinibatchSize` option casing, and ran GPU/CPU SPRT suite (all LLRs inside [-2.944, +2.944], inconclusive; no strength claim).
- Completed fusion/ranker tuning sweeps: deployed `models/maxxen1.0.0.ranker` and `config/maxxen.toml` defaults (`weight_ranker=0.25`, `confidence_fallback_threshold=0.25`) held.
- Added `docs/M5_REPORT.md` and archived 76 M5 manifests on the data lake.

### M6 - Deep-BT4 GPU ranker profile, GPU SPRT v4, release locks, and M6 report (`f05f845`, 2026-12-29)

- Generated deep-BT4 CUDA labeling shards (`oracle_q_m4run01_3000_bt4_deep.jsonl.gz`, `oracle_q_seed1000_bt4_deep.jsonl.gz`) and trained deep-BT4 ranker (`models/maxxen1.0.0.deep_bt4.ranker`, 34,856 B, hidden 48, affine calibration).
- Promoted deep-BT4 ranker as GPU/CUDA-only profile (`config/maxxen_gpu.toml`, `cuda-fp16`, BT4, `minibatch_size=16`, `ready_timeout_ms=240000`, `search_grace_ms=25000`); kept default CPU profile `config/maxxen.toml` and M4 ranker unchanged.
- Ran GPU SPRT v4 on Kaggle T4 (all LLRs inside [-2.944, +2.944] - inconclusive; no strength claim) and locked release baselines in `config/baselines.lock`.
- Tagged release **`v1.0.0`** at `f05f845` and added `docs/M6_REPORT.md`.
- Post-tag docs addendum `6987fd4` (2026-12-29): round-2 deep-BT4 unseen-batch validation confirmed the promoted Profile B model was unchanged.

[Unreleased]: https://github.com/xmanya26911-bit/maxxenchess/compare/v1.0.1...HEAD
[1.0.1]: https://github.com/xmanya26911-bit/maxxenchess/releases/tag/v1.0.1
[1.0.0]: https://github.com/xmanya26911-bit/maxxenchess/releases/tag/v1.0.0
