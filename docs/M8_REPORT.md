# M8 Report — Triumviratus 9.0 Integration, `triumvirate` Fusion Mode & Local Verification

**Status:** M8 C++/tooling integration implemented, tested and locally smoke-verified on top of the M7 release commit `7c18bb36c27313eb8e4e7c9ae5f71275c5984435` (this commit stages the M8 files + M7 v16 k1 addendum docs). **No M8 strength/Elo claim is made** until fair Kaggle CPU-only SPRT reaches its pre-registered bounds (±2.944, elo0=0, elo1=10, alpha=beta=0.05). **Disclosure:** M8 arms combine official **Stockfish dev-20261229-8af363cd** and official **Triumviratus 9.0** (Tors3/Triumviratus v9.0, GPL-3.0); opponent arms are latest Stockfish dev-20261229 or Triumviratus 9.0. Stockfish dev is newer than Stockfish 19; comparisons must always label engines/versions/resources.

---

## 1. Official Triumviratus 9.0 Assets

- Release: `https://github.com/Tors3/Triumviratus/releases/tag/v9.0` (`id name Triumviratus - 9.0`, embedded network `nn-lex-hortensia.nnue`, official `bench` = 172,532 nodes).
- All assets verified SHA-256 against official `SHA256SUMS.txt` / `SHA256SUMS_linux.txt` (7/7 assets; full manifest `stage/tri_9.0/tri_9.0_assets_manifest.json` SHA `b5db56f1b2c90344f0c8d3a0d04708e3c9d307ea512038f2dfbec1dd92d809e0`, by @colab-cuda):

| Asset | Bytes | SHA-256 |
|---|---:|---|
| `Triumviratus_9.0_windows_universal.exe` (installed `engines/triumviratus/`) | 208,986,624 | `00c46e5d333acbafbe5bddfbfaa4cb2fe813f08c90b1f9ad5df25f4fd9669013` |
| `Triumviratus_9.0_linux_avx512` | 208,893,776 | `a0266b06ef35860182f0261e7f763afe592f834c80eacedb54e8849482d94f42` |
| `Triumviratus_9.0_linux_avx2` | 208,876,352 | `5eabe7a54494c22eb14462513a41991279220283dea693851621f753cb435e4b` |
| `Triumviratus_9.0_linux_avx2-nopext` | 208,864,064 | `8619b163fd809bf003dc27dc0c4d980cc51ae8ca4f1e799dc642b18c7b3eb053` |
| `Triumviratus_9.0_linux_sse41` | 208,753,776 | `f0d1271411cf77a0900c2fbcc6cc5bda70ccbb73a02e5cf634f063a72e7690ff` |
| `nn-lex-hortensia.nnue` (embedded in binaries) | 205,649,601 | `5a33b3786b608819434cd8fc500054e94effa78509eb69ba0a9c089740a9590c` |

- UCI options observed: `Hash` (64..65536, default 64), `Threads` (1..12), `NumaSpread`, `MultiPV`, `UCI_ShowWDL`, `UCI_Chess960`, `UCI_AnalyseMode`, `Ponder`, `Move Overhead` (default 10), `EvalFile` (default embedded `nn-lex-hortensia.nnue`), `SyzygyPath`, `SyzygyProbeDepth`, `Syzygy50MoveRule`, `SyzygyProbeLimit`.
- Startup emits `info string ...` lines on stdout before `uciok`/`readyok` (e.g. `info string Hash: 64 MB ...`, `info string NNUE weights: shared ...`); `UciEngine::handshakeAndConfigure` tolerates them and mock-UCI unit tests cover this.
- Stockfish dev asset reused from M7: `stockfish-windows-x86-64-universal.exe` SHA `fd752b94...` / Linux `873e5e9e...` (official `dev-20261229-8af363cd`).

---

## 2. C++ Integration (`7c18bb3` → M8 commit)

**Files changed (15 tracked files + 3 new files):** `CMakeLists.txt`, `include/maxxen/{config.hpp,engine_supervisor.hpp,fusion.hpp}`, `src/{config.cpp,uci_engine.cpp,engine_supervisor.cpp,fusion.cpp,logger.cpp,main.cpp}`, `scripts/run_sprt.py`, `schemas/candidate_record_v1.json`, `tests/{test_config_uci.cpp,test_fusion.cpp,test_run_sprt_config.py}`, new `tests/test_supervisor_tri.cpp`, new `config/maxxen_triumvirate.toml`, new `scripts/fetch_triumviratus.py`.

### 2.1 `[engines.triumviratus]` config

`Config::triumviratus` (`EngineConfig`) parses `enabled` (default `false`), `path` (default `engines/triumviratus/Triumviratus_9.0_windows_universal.exe`), `args`, `threads`, `hash_mb`, `multipv`, `move_overhead_ms`, `ready_timeout_ms`, `search_grace_ms`, `eval_file`, `syzygy_dir`/`syzygy_pieces` (fallback to `[fusion]` values when unset/empty), `syzygy_probe_depth`, `syzygy_50move_rule`. Existing configs (`maxxen.toml`, `maxxen_gpu.toml`, `maxxen_sf.toml`, `maxxen_sf_dev.toml`) load with `triumviratus.enabled=false`, untouched protected hashes.

### 2.2 `triumvirate` fusion mode semantics

New keys in `[fusion]` (defaults do not affect existing modes): `use_tri_wdl=false`, `w_tri_opening=0.50`, `w_tri_middlegame=0.50`, `w_tri_tactical=0.35`, `w_tri_endgame=0.45`, `tri_missing_penalty=-1.0` (`<0` reuses `missing_penalty`), `tri_agreement_bonus=0.01`, `tri_ranker_compat=false`.

`FusionDecision fuseCandidates(pos, sf, lc0, tri, cfg, ranker, syzygy)`:

1. **Expected scores per candidate/engine:** SF uses `expected_from_sf_fields` (cp logistic `k=0.00368208`, opt-in SF WDL, mate 1/0); Triumviratus uses the same cp/mate scale with opt-in `use_tri_wdl` (`wdlWin + 0.5*wdlDraw` when `tri_wdl` present); Lc0 uses existing Lc0 score when enabled.
2. **Missing candidate penalty:** `exp_E = clamp01(bestExp_E - penalty_E)`, `penalty_Tri = tri_missing_penalty>=0 ? tri_missing_penalty : missing_penalty`; optional clamp to engine's last-ranked expected score when `missing_penalty_clamp=true`.
3. **Phase classification:** tactical if SF or Tri top has mate, or either top/second margin ≥ `tactical_margin_cp` (90), or forcing top (capture/check/promotion) with margin ≥ 40, or `sf_mpv1_compat` + single-candidate forcing top; else opening (`fullmove <= 8`), endgame (`nonPawnMaterial <= 13`), else middlegame.
4. **Weights:** phase `(wSf, wTri, wLc0)`; unavailable engines zeroed; remaining weights normalized to 1.0 (e.g. Lc0 disabled → SF/Tri sum to 1.0).
5. **Candidate score:** `base = wSf*sfExp + wTri*triExp + wLc0*lc0Exp`; `+ tri_agreement_bonus` when move appears in both SF & Tri; `+0.01` once when Lc0 agrees with SF or Tri; Syzygy probe identical to hybrid (root 5-piece exact WDL/DTZ takes precedence; non-root TB WDL ±0.05).
6. **Gates:** existing SF floor/mate penalties + SF MPV1 trust penalty (compared against Lc0 if enabled else Tri top); Tri analog `tri_floor_penalty` (+0.35 if drop > `tactical_floor_cp`), `tri_mate_penalty` (+0.50 if Tri top mates and candidate lacks Tri winning mate), `tri_losing_mate` (+1.0).
7. **Ranker:** only applied if `tri_ranker_compat=true` and ranker enabled/loaded (old Lc0-trained rankers are OOD without Lc0 features); Syzygy root override still resets ranker weight to 0.
8. **Sources:** `fusion-consensus` if SF & Tri agree on chosen (and Lc0 if enabled also agrees); else `fusion-triumvirate` when ≥2 engines available; else single engine (`stockfish`/`triumviratus`/`lc0`).

### 2.3 Supervisor / UCI / telemetry / logger

- `EngineSupervisor` starts/checks/`ucinewgame`/stops/shuts down third `UciEngine("triumviratus")` only when enabled; `searchTriumvirate` runs SF, Tri and optional Lc0 in parallel threads with the same `go` arguments/clock/movetime handling, optional consensus early-stop, crashed/hung engine cleanup, and fallback chain SF → Tri → Lc0 when fusion fails.
- `setFusionMode` accepts `triumvirate`; `main.cpp` advertises `FusionMode ... var triumvirate` and `TriumviratusPath` setoption (restart on change).
- `UciEngine` configures Triumviratus with `Threads`, `Hash`, `MultiPV`, `Move Overhead`, `UCI_ShowWDL=true`, optional `EvalFile`, and shared Syzygy options (only when advertised and directory exists).
- Telemetry (triumvirate mode only): `mode=level2 class=... src=... disagree=... reason=... w_sf=... w_tri=... w_lc0=... tri=1 ranker=... w_rank=... syz=... chosen=... merged=...`. Existing hybrid/single strings are byte-identical (no `w_tri`/`tri` fields).
- CandidateRecord v1 JSONL additive fields (schema `required` unchanged; existing records still validate): per candidate `tri_rank`, `tri_cp`, `tri_mate`, `tri_depth`, `tri_nodes`, `tri_wdl`, `tri_pv`, `tri_score`, `in_tri`; `fusion` object adds `weight_tri` (0.0 in non-tri modes) and `tri_available` (false in non-tri modes).

---

## 3. Profile & Tooling

- **`config/maxxen_triumvirate.toml`:** `fusion.mode="triumvirate"`; internal SF dev 2T/512 MB MPV2 MO30; Triumviratus 9.0 2T/512 MB MPV2 MO30, `ready_timeout_ms=60000`, `search_grace_ms=2000`; Lc0 disabled; ranker disabled (`weight_ranker=0.0`); Syzygy 5-piece (`bench/syzygy`, `probe_depth=1`, `50move_rule=1` for SF/Tri/fusion root); phase weights SF/Tri opening .50/.50, middlegame .55/.45, tactical .70/.30, endgame .60/.40; `missing_penalty=0.08`, `tri_missing_penalty=-1.0`, `tri_agreement_bonus=0.01`, `tri_ranker_compat=false`, `use_tri_wdl=false`; `log_disagreements=true`, `log_all=false`. Linux path override comments included. (Tuner/flywheel may override via profiles.)
- **`scripts/fetch_triumviratus.py`:** downloads official v9.0 Windows universal exe or auto-selected Linux variant (`/proc/cpuinfo`: `avx512f`+`avx512bw`+`avx512vl`+`avx512dq` → avx512; `avx2`+`bmi2` → avx2; `avx2` → avx2-nopext; else sse41), verifies SHA-256, installs under `engines/triumviratus/` (chmod +x on Linux), verifies UCI `id name Triumviratus - 9.0`; refuses to touch Stockfish directories; supports `--asset PATH`, `--variant`, `--dest`, `--force`.
- **`scripts/run_sprt.py`:** `SUMMARY_SECTIONS`/`SUMMARY_KEYS` include `engines.triumviratus` and new fusion keys; `--matchup maxxen_vs_tri` and `maxxen_vs_opp`; generic opponent flags `--opp-exe`, `--opp-name`, `--opp-file` (EvalFile); internal Tri flags `--internal-tri-exe`, `--tri-threads`, `--tri-hash`, `--tri-multipv`, `--tri-move-overhead-ms`, `--tri-eval-file`; dry-run and `fair_match_meta` record `opponent_kind`, `opponent_exe`, `opponent_exe_sha256`, `opponent_name`, `opponent_file`, `internal_tri_exe`, `internal_tri_exe_sha256`, `internal_tri_threads`, `internal_tri_hash_mb`, `internal_tri_multipv`, `internal_tri_eval_file`. Existing matchups/flags preserved.
- **Dry-run command shapes verified** (with Linux/Windows paths; on Linux kernels absolute paths stay unchanged; use `--base-config config/maxxen_triumvirate.toml`):
  1. MAXXEN-Triumvirate vs Stockfish dev: `--matchup maxxen_vs_sf --base-config config/maxxen_triumvirate.toml --internal-sf-exe <sfdev> --internal-tri-exe <tri> --sf-exe <sfdev> --opp-name StockfishDev --opp-sf-threads 4 --opp-sf-hash 512 --opp-sf-option MultiPV=1 --syzygy-dir "" --opp-syzygy-dir ""` → internal SF 2T/512 MPV2 + Tri 2T/512 MPV2, opponent SF dev 4T/512 MPV1.
  2. MAXXEN-Triumvirate vs Triumviratus 9.0: `--matchup maxxen_vs_tri --base-config config/maxxen_triumvirate.toml --internal-sf-exe <sfdev> --internal-tri-exe <tri> --opp-exe <tri> --opp-name Triumviratus9 --opp-sf-threads 4 --opp-sf-hash 512 --opp-sf-option MultiPV=1 ...` → internal SF 2T + Tri 2T, opponent Tri 4T/512 MPV1.
  3. SF-only dev baseline vs Triumviratus 9.0: `--matchup maxxen_vs_tri --base-config config/maxxen_sf_dev.toml --internal-sf-exe <sfdev> --opp-exe <tri> --opp-name Triumviratus9 --sf-threads 4 --sf-hash 512 --sf-multipv 1 --opp-sf-threads 4 --opp-sf-hash 512 --opp-sf-option MultiPV=1 ...`.
  4. Wrapper control vs Stockfish dev: `--matchup maxxen_vs_sf --base-config config/maxxen_sf_dev.toml --internal-sf-exe <sfdev> --sf-exe <sfdev> --opp-name StockfishDev --sf-threads 4 --sf-hash 512 --sf-multipv 1 --opp-sf-threads 4 --opp-sf-hash 512 --opp-sf-option MultiPV=1 ...`.

---

## 4. Verification (Quiet CPU, 2026-12-30 ~13:05–13:12 local IST)

- **Build:** `cmake --build build --parallel 4` → rc=0, 0 warnings. New production binary `build/maxxen-1.0.0.exe` (not committed; gitignored build).
- **Unit tests:**
  - `build/maxxen_config_uci_tests.exe` → `CONFIG_UCI_UNIT_TESTS_PASS checks=144` (existing configs unchanged incl. tri disabled; `maxxen_triumvirate.toml` profile assertions; tri syzygy overrides; mock Tri UCI options + `info string` handshake tolerance).
  - `build/maxxen_fusion_tests.exe` → `FUSION_UNIT_TESTS_PASS`, `RANKER_UNIT_TESTS_PASS latency_ms=0.00235425 version=2`, `SYZYGY_UNIT_TESTS_PASS` (triumvirate weights/normalization, missing penalty/clamp, agreement bonus, `use_tri_wdl`, tri mate gate, ranker gating, tri Syzygy root override, telemetry; existing hybrid summary unchanged).
  - `build/maxxen_supervisor_tests.exe` → `SUPERVISOR_TRI_TESTS_PASS` (mock SF+Tri parallel search in `triumvirate` mode, `w_sf=0.50 w_tri=0.50 tri=1`, additive JSONL tri fields, mode switch hybrid, Tri crash fallback to SF with `w_tri=0.00 tri=0`).
  - `python tests/test_run_sprt_config.py` → `RUN_SPRT_CONFIG_UNIT_TESTS_PASS`; `python tests/test_run_sprt_llr.py` → `RUN_SPRT_LLR_UNIT_TESTS_PASS`.
- **Regression on quiet CPU:**
  - `tests/test_m4_end_to_end.py --skip-match` → PASS (parity 80 recs/443 cands `max_abs_diff=4.985e-12`, mismatches=0; live hybrid ranker + Syzygy PASS).
  - `tests/test_m1_uci.py` → PASS 7/7 (incl. 2-game CuteChess match 6.1s).
  - `tests/test_m2_fusion.py` → PASS 4/4 (live hybrid telemetry unchanged: `w_sf=0.50 w_lc0=0.50`, schema validator OK records=3, SF19-only SPRT smoke 9.2s).
- **`scripts/fetch_triumviratus.py`:** `py_compile` PASS; idempotent real check on installed Windows binary → `Binary SHA-256: 00c46e5d... OK`, `UCI check OK: id name Triumviratus - 9.0`, rc=0; verifier independently tested all 5 SHA constants, guard rejection, SHA-mismatch rejection and Win binary `verify_uci` PASS (#531).
- **Live UCI & 2-game CuteChess smoke (`stage/opt/verify_m8_triumvirate_local.py`) → `M8_TRIUMVIRATE_LOCAL_SMOKE_PASS`:**
  - Startpos with `config/maxxen_triumvirate.toml`: rc=0, `bestmove e2e4 ponder e7e5`, telemetry `mode=triumvirate ... src=fusion-consensus disagree=0 ... w_sf=0.50 w_tri=0.50 w_lc0=0.00 tri=1 ranker=0 w_rank=0.00 syz=0 chosen=e2e4 merged=2`, `time_ms=1001`; children: Triumviratus 9.0 + Stockfish dev running, no Lc0; stderr only `syzygy loaded: D:\MAXXENCHESS\bench\syzygy max_pieces=5`, no ranker/lc0/error lines; `uci` lists `FusionMode ... var triumvirate` and `TriumviratusPath`.
  - 3-piece endgame FEN `8/8/8/8/8/4k3/4P3/4K3 w - - 0 1`: `bestmove e1f1 ponder e3f4`, `w_sf=0.50 w_tri=0.50 w_lc0=0.00 tri=1 ranker=0 ... syz=1`, `src=fusion-triumvirate`.
  - 2-game CuteChess smoke `maxxen_vs_tri` vs Triumviratus 9.0 4T/512 MPV1 (base config `maxxen_triumvirate.toml`, internal SF dev 2T/512 + Tri 2T/512, `st=0.05`, `timemargin=20000`, `--syzygy-dir "" --opp-syzygy-dir ""`, dev_16 opening slice `[0]`, seed 20261230): 2/2 games, 0W/1D/1L, 16.86 s, 173 hybrid records, `bad_schema=0`, `bad_weights=0`, `tri_rank_moves=173`, `sf_rank_moves=173`, `ranker_moves=0`, `lc0_cand_nonnull=0`; report confirms `opponent_kind="triumviratus"`, `opponent_name="Triumviratus9"`, internal Tri 2T/512 MPV2, internal SF 2T/512 MPV2, fusion mode `triumvirate`, Lc0/ranker off, Syzygy off (as commanded). **This 2-game smoke is functional only — not a strength result.**
- **Protected defaults unchanged:** `config/maxxen.toml` (`A4FEC30B...`), `config/maxxen_gpu.toml` (`52F9AF1A...`), `config/maxxen_sf.toml` (`1326E071...`), `config/maxxen_sf_dev.toml` (`1B622EA6...`), `config/baselines.lock` (`ACE8C5EE...`), `models/maxxen1.0.0.ranker` (`4C5E99A1...`), `models/maxxen1.0.0.deep_bt4.ranker` (`CED993D2...`). Engines (`engines/stockfish-19/`, `engines/stockfish-dev/`, `engines/triumviratus/`, `stage/tri_9.0/`) are gitignored.

---

## 5. Planned M8 Kaggle CPU-Only SPRT (Not Yet Complete)

Pre-registered plan target (coordinator #519, @linux-sprt staging): `enable_gpu=false`, 4 vCPU Kaggle Xeon, equal 4T/512 MB resources, `st=1.0`, `timemargin=20000`, `concurrency=1`, UHO-200 fresh shuffle seed **20261230**, Syzygy **off both sides** in Kaggle kernels, SPRT bounds ±2.944 (`elo0=0, elo1=10, alpha=beta=0.05`).

1. **MAXXEN-Triumvirate vs latest Stockfish** (`maxxen_vs_sf`): internal SF dev 2T/512 + Tri 9.0 2T/512 vs opponent SF dev 4T/512 MPV1 (primary target).
2. **MAXXEN-Triumvirate vs latest Triumviratus** (`maxxen_vs_tri`): same Maxxen profile vs opponent Tri 9.0 4T/512 MPV1 (primary target).
3. **MAXXEN SF-only baseline vs latest Triumviratus** (`maxxen_vs_tri`, base `config/maxxen_sf_dev.toml`, internal SF dev 4T/512).
4. **Wrapper control vs Stockfish dev** (`maxxen_vs_sf`, internal SF dev 4T/512 vs opponent SF dev 4T/512) to calibrate wrapper ~50%.
5. Optional direct SF dev vs Tri 9.0 baseline context.

- **Honest scope:** combining SF dev and Tri 9.0 is a distinct multi-engine profile; beating latest Stockfish dev or Triumviratus 9.0 at equal 4 vCPU is not guaranteed. Results will be reported with exact W/D/L, Elo/CI, pooled CuteChess BayesElo LLR and disclosure regardless of outcome. Preliminary local exploratory baseline (coordinator task-4750, partial 4 games after kill: SF dev 1W/3D/0L) is not a valid SPRT result and is not used as evidence.
- Also pending: local paired policy sweeps (MPV1/2/3, weights, `use_tri_wdl`, missing penalty, agreement bonus, 2T+2T vs 4T+4T oversubscribed with disclosure) by @ranker-flywheel/@tuner; any profile winner will be promoted only after verified SPRT.

---

## 6. M7 v16 k1 Final Addendum

M7 release commit `7c18bb3` documented the interim 328 g SPRT crossing (+3.0441) while acc1 v16 k1 was still running. k1 completed cleanly (94m31s) and was validated/archived (verifier PASS #518). Final v16 pool (`v16_sfdev_pooled_summary.json`, 27,087 B, SHA `ebe7f130493e5123d1ec911778b35cfcd6f3142db828ce610ccb10007e81b702`, H manifest `sprt-m7-cpu-sfdev-v16-pooled`):

- v16 main 96 g: 32W/52D/12L (60.42%, +73.46 Elo [+27.43, +122.19], LLR +1.2565); v16 wrapper 32 g: 10/14/8 (LLR +0.0773).
- **v13..v16 main dev-eq 352 g: 125W/166D/61L (59.09%), Elo +63.88 CI95 [+37.74, +90.76], CuteChess BayesElo LLR +3.3415 ≥ +2.944.**
- v12 pure + v13..v16 main 360 g: 127/170/63, LLR +3.3330; v12 all dev + main 368 g: LLR +3.3665.
- v13..v16 wrapper 112 g: 30/57/25 (52.23%, LLR +0.1970); v12..v16 wrapper 120 g: 31/60/29 (50.83%, LLR +0.0144).
- 44 slice starts s0..s172 = 176 distinct UHO openings, 0 FEN overlaps; spare s176..s196 unused (no v17). Disclosure unchanged: internal official SF dev-20261229-8af363cd vs opponent SF19, equal 4T/512 MPV1, no Syzygy, st=1 s/move on Kaggle 4 vCPU.

See [M7 Report](M7_REPORT.md) for full tables.
