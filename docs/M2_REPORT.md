# M2 Report — Level 2 Fusion Layer

**Milestone:** M2 (complete; verified by `tests/test_m2_fusion.py` -> `VERDICT: PASS` and `tests/test_m1_uci.py` regression -> `VERDICT: PASS`)
**Date (UTC):** 2026-12-28

---

## 1. Implemented Components

| Module | Responsibility |
|---|---|
| `include/maxxen/engine_types.hpp` | Shared `EngineCandidate` (MultiPV move, rank, depth, cp/mate, nodes/visits, normalized WDL, PV) and `SearchResult` types. |
| `third_party/chess/chess.hpp` | Vendored MIT header-only chess library (`Disservin/chess-library` @ `19b1ba5988df79135383892bd9c5131a7d2ce7b8`); FEN parsing, move legality/canonicalization, material/phase features, capture/check/forcing flags. |
| `include/maxxen/fusion.hpp` / `src/fusion.cpp` | Level 2 fusion arbiter: SF/Lc0 eval normalization to shared expected-score scale (`logistic(0.00368208·cp)` + mate/WDL handling), position classification (`opening` / `middlegame` / `tactical` / `endgame`) with weights, tactical/mate safety floor, disagreement detection (`move_mismatch`, `eval_gap`), deterministic tie-breaking. |
| `include/maxxen/logger.hpp` / `src/logger.cpp` | `DisagreementLogger` writing `CandidateRecord` v1 JSONL lines with `engine_lock_hash` (built-in SHA-256 of `config/baselines.lock`), candidate tables from both engines, tactical flags, and fusion metadata. |
| `src/uci_engine.cpp` | Upgraded `waitBestmove` to parse MultiPV `info` lines (`multipv`, `depth`, `score cp/mate`, `nodes`, `wdl`, `pv`) from both SF19 and Lc0; Lc0 configured with `UCI_ShowWDL=true`, `ScoreType=centipawn`, `MultiPV`; SF configured with `SyzygyPath`/`SyzygyProbeLimit` when directory exists. |
| `src/engine_supervisor.cpp` | Parallel SF19 + Lc0 hybrid execution (`searchHybrid`), shared time budgets (`TimeBudget.soft_budget_ms`), fusion arbitration, lazy JSONL logging, plus `FusionMode` dispatch (`hybrid` / `single` / `stockfish_only` / `lc0_only`). |
| `src/main.cpp` | Added UCI option `FusionMode` (default `hybrid`), game/move counters for record IDs, telemetry `info string` with fusion summary. |
| `config/maxxen.toml` | Full `[fusion]` and `[data]` configuration sections (routing weights/thresholds, syzygy path, stage dir, logging flags). |
| `scripts/validate_candidate_record.py` | Schema validator for `CandidateRecord v1` JSONL records. |
| `tests/test_fusion.cpp` | C++ unit test for deterministic fusion, normalization/WDL precedence, tactical routing + mate floor, endgame weights, missing-engine handling. |
| `tests/test_m2_fusion.py` | End-to-end M2 acceptance suite (unit + live hybrid + schema + CuteChess SF-only SPRT smoke + H: staging). |

---

## 2. Verification Evidence

### A. Fusion unit tests (`build/maxxen_fusion_tests.exe`)
- `FUSION_UNIT_TESTS_PASS` — verified startpos parsing (ply 0, 32 pieces, material 62), deterministic weighted fusion (Lc0 WDL `d2d4` 0.575 vs `e2e4` 0.56 outweighs SF +10cp margin), opening weights `0.50/0.50`, tactical routing + mate safety floor (`f7g7` over `f7b7` with `sf_mate_penalty`), endgame weights `0.70/0.30`, and missing-engine fallback (`w_sf=1.0, w_lc0=0.0`).

### B. Live parallel hybrid + CandidateRecord v1 logging (`tests/test_m2_fusion.py`)
Local smoke profile uses SF19 (4 threads, MultiPV 5) + Lc0 `v0.33.0-rc0` `onnx-cpu` with T1-256x10 net (MultiPV 3, WDL/centipawn) — no CUDA GPU locally.

| Position | Time | Telemetry (from `info string maxxen`) |
|---|---|---|
| `position startpos` | 1.63s | `engine=fusion-level2 mode=hybrid time_ms=1623 mode=level2 class=opening src=fusion-level2 disagree=1 reason=move_mismatch w_sf=0.50 w_lc0=0.50 chosen=e2e4 merged=5` |
| `startpos moves e2e4 e7e5 g1f3 b8c6 f1b5 a7a6` | 0.51s | `engine=fusion-consensus mode=hybrid time_ms=504 mode=level2 class=opening src=fusion-consensus disagree=0 reason=none w_sf=0.50 w_lc0=0.50 chosen=b5a4 merged=5` |
| `fen 7k/5Q2/6K1/8/8/8/8/8 w - - 0 1` | 0.52s | `engine=fusion-level2 mode=hybrid time_ms=518 mode=level2 class=tactical src=fusion-level2 disagree=1 reason=move_mismatch w_sf=0.80 w_lc0=0.20 chosen=f7f8 merged=5` |

- Log file written to `stage/m2_hybrid_test/disagreements/hybrid_<pid>.jsonl` (3 records).
- `scripts/validate_candidate_record.py`: `OK records=3 schema=candidate_record_v1` -> `VERDICT: PASS`.
- FEN/ply verified for all 3 records (startpos ply 0, Ruy Lopez ply 6 FEN `r1bqkbnr/1ppp1ppp/p1n5/1B2p3/4P3/5N2/PPPP1PPP/RNBQK2R w KQkq - ...`, tactical phase `tactical`); all records contain both SF and Lc0 candidates and 64-hex `engine_lock_hash`.

### C. SF19-only SPRT smoke (CuteChess 1.5.1)
- `maxxen-1.0.0.exe` (`option.FusionMode=stockfish_only`) vs Stockfish 19, `tc=2+0.02`, 2 games, fixed `dev_16.epd` opening, SPRT `elo0=0 elo1=10 alpha=0.05 beta=0.05`.
- Completed in **9.4s**, results `['0-1', '1-0']`, PGN saved and staged.

### D. H: Data Lake Staging (SHA-256 verified)
- `disagreements/m2/m2_hybrid_sample_20261228.jsonl.gz` (3 validated records) + manifest `m2-hybrid-sample.json` — verified.
- `sprt/m2/m2_sf_only_sprt.pgn` + manifest `m2-sf-only-sprt.json` — verified.

### E. M1 Regression (`tests/test_m1_uci.py` with `FusionMode=single`)
- All 7 tests `VERDICT: PASS`: handshake 0.39s, SF depth 8 `e2e4` 0.06s, stop `e2e4` 0.00s, Lc0 primary swap `d2d4` 0.82s, crash fallback Lc0 `d2d4` 1.04s + SF restart `e2e4` 0.38s, config swap without rebuild `d2d4`/`e2e4`, CuteChess 2-game match completed (`['0-1', '1-0']`, 15.4s).

---

## 3. Notes & Pending Items

- **Syzygy 5-piece:** Config and SF19 `SyzygyPath` / `SyzygyProbeLimit` pass-through implemented, endgame routing weights `0.70/0.30` active. Full 5-piece file set measured from Lichess tables: **290 files, 938.4 MB** (145 WDL = 377.8 MB + 145 DTZ = 560.6 MB); file download is scheduled as a background sync task so SF19 activates exact tablebases automatically once `bench/syzygy/` is populated.
- **Kaggle CUDA Lc0 build:** Local host has no CUDA GPU, so M2 live hybrid tests use `onnx-cpu` + T1 net smoke profile. Building pinned Lc0 master commit `fbe586b6...` with CUDA/ONNX-GPU on Kaggle and validating the pinned **BT4-it332** net (382.6 MB) is the immediate next step before strength SPRT and M3 dataset collection.
