# M7 Report — SF-Only Pivot, Official Stockfish dev-20261229 CPU SPRT & Final SF-Only Profile

**Status:** M7 release committed at `7c18bb36c27313eb8e4e7c9ae5f71275c5984435` (parent `73d4909`), with v16 k1 final addendum added afterwards (#513/#518, verifier PASS). **SPRT upper bound crossed (H1 accepted):** final pooled v13..v16 main dev-eq equal-resource arm **352 g: 125W/166D/61L (59.09%), Elo +63.88 CI95 [+37.74, +90.76], CuteChess BayesElo SPRT LLR +3.3415 ≥ +2.944** (v12 pure + v13..v16 main 360 g: 127/170/63, LLR +3.3330; v12 all dev + main 368 g: LLR +3.3665; v16 k1 completed after the 328 g interim crossing +3.0441 used at release; summary `v16_sfdev_pooled_summary.json` 27,087 B SHA `ebe7f130493e5123d1ec911778b35cfcd6f3142db828ce610ccb10007e81b702`, H manifest `sprt-m7-cpu-sfdev-v16-pooled`). **Scope & disclosure:** this tests internal official **Stockfish dev-20261229-8af363cd** wrapped in SF-only MAXXEN (4T/512 MB MPV1 MO30, ranker off, Syzygy off) vs opponent official **Stockfish 19** (4T/512 MB MPV1, no Syzygy) at 1 s/move on UHO-200 — different Stockfish versions, equal resources, wrapper control SF19-vs-SF19 112 g = 50.45% (LLR -0.037) / 120 g = 50.83% (LLR +0.014). It is **not** a claim of superiority over full-strength Leela/full LTC Stockfish or an equal-version MAXXEN fusion uplift; local 5-piece Syzygy arm (Maxxen-only) 160 g was +37.05 Elo, LLR +0.824 (CI includes 0).
**Date (UTC):** 2026-12-30
**Hardware profile:** Kaggle CPU kernels (4 vCPU Intel Xeon @ 2.00/2.20 GHz, 32 GB RAM, `enable_gpu=false`, no GPU/Lc0); local Windows Ryzen 5 5600GT (6C/12T, 7.4 GB RAM, no CUDA); CuteChess 1.5.1; UHO-200 book with `shuffle_seed=20261229`; 8 games per job (4 openings × 2 colors), `st=1.0`, `concurrency=1`, `timemargin=20000`.

---

## 1. SF-Only Pivot & Chosen Profile

Following the M7 strategic pivot (#320/#327), MAXXEN removes **Leela/Lc0** from active play while preserving the Level-2/Level-3 hybrid pipeline (`fusion.mode = "hybrid"`):

- `engines.lc0.enabled = false`: no Lc0 process is spawned, no GPU is required.
- Runtime telemetry reports `w_sf=1.00 w_lc0=0.00`; no both-engine bonus / trust penalty; candidate list is Stockfish-only; Lc0 candidate fields are null.
- Stockfish-only root Syzygy probing (5-piece `bench/syzygy`, `probe_depth=1`, `50move_rule=1`) and optional ranker remain available in the fusion layer; Lc0 candidates are absent.

**Final chosen SF-only profile (staged in `config/maxxen_sf_dev.toml`):**

- Internal engine: official **Stockfish dev-20261229-8af363cd** (`engines/stockfish-dev/stockfish.exe` on Windows / `engines/stockfish-dev/stockfish` on Linux), **4 threads / 512 MB hash / MultiPV=1 / Move Overhead=30 ms**.
- Fusion: `hybrid` mode, `w_sf=1.00 w_lc0=0.00`, 5-piece Syzygy root probing (`syzygy_dir="bench/syzygy"`, `syzygy_pieces=5`, `syzygy_probe_depth=1`, `syzygy_50move_rule=1`).
- Ranker: **disabled** (`enabled=false`, `weight_ranker=0.0`).
- Lc0: **disabled** (`enabled=false`).
- Data logging: `log_all=false`, `log_disagreements=true`, `stage_dir="stage"`.

Selection evidence is summarized in §5: on paired local slices s0..s16 (40 g each), **A: dev MPV1+Syzygy (ranker OFF)** scored 14W/21D/5L (61.25%, +79.53 Elo, LLR +0.544) vs **B: dev MPV3+mp1raw w.30+Syzygy** 14W/14D/12L (52.5%, +17.39 Elo, LLR +0.062); paired A−B mean difference +0.0875 (SE 0.0534, CI95 [-0.0171, +0.1921]; A better on 13 pairs, B on 6, 21 tied).

---

## 2. M7 Implementation & Artifacts

Commits on `main` after M6 release (`f05f845`, tag `v1.0.0`):

| Commit | Description |
|---|---|
| `a4cd30b240ccd59d05dbe52468308e72ba25d494` | Lc0 `MoveOverheadMs`/`SyzygyPath` optional config wiring + multiplexing SPRT support (v7–v10, prior stage). |
| `5bfdacf3108a54128cdab940ffdb8feffe38714e` | SF-only core: `config/maxxen_sf.toml` (SF19-only profile), explicit `[engines.stockfish]` Syzygy overrides (`syzygy_dir`/`syzygy_pieces`) in `src/config.cpp`, `scripts/run_sprt.py` `--sf-only`/`--no-lc0-enabled`/`--no-ranker`/`--opp-syzygy-dir`, tests. |
| `73d4909e9ec737e1d03f06b12139975a641641e3` | v12 SF-dev support: `scripts/run_sprt.py` `--internal-sf-exe`, `--sf-eval-file`, merge-config Stockfish path honored, disclosure fields in dry-run/report metadata, tests. |

**Staged release files on top of `73d4909` (uncommitted until SPRT ±2.944 + verifier PASS):**

- `config/maxxen_sf_dev.toml` — final SF-only release profile (details §1; Linux path note in header).
- `scripts/fetch_stockfish_dev.py` — downloads the official `stockfish-dev-20261229-8af363cd` release asset for the host platform (Windows zip or Linux tar.gz), verifies archive SHA-256, extracts the binary, verifies binary SHA-256, installs to `engines/stockfish-dev/stockfish.exe` (Windows) or `engines/stockfish-dev/stockfish` (Linux, `chmod +x`), verifies UCI `id name Stockfish dev-20261229-8af363cd`; refuses to target `engines/stockfish-19/`, keeps SF19 untouched. Supports optional `--archive PATH`, `--dest PATH`, `--platform {auto,windows,linux}`, `--force`.
- `tests/test_config_uci.cpp` — added `config/maxxen_sf_dev.toml` assertions (**106 checks** total, PASS).
- `README.md` — SF-only quickstart (fetch script + `maxxen_sf_dev.toml` + optional `maxxen_sf.toml`), M7 status section, doc link.
- `docs/M7_REPORT.md` — this report.

Existing SF-only controls also retained: `config/maxxen_sf.toml` (internal SF19 4T/512 MB MPV3 + deployed deep ranker w=0.25 + Syzygy 5-piece), `config/maxxen.toml` (M4 CPU default), `config/maxxen_gpu.toml` (M6 GPU/CUDA profile) untouched.

---

## 3. Stockfish dev-20261229-8af363cd Asset Provenance

- Official release tag: `stockfish-dev-20261229-8af363cd` (`https://github.com/official-stockfish/Stockfish/releases/tag/stockfish-dev-20261229-8af363cd`).
- Official URLs:
  - `https://github.com/official-stockfish/Stockfish/releases/download/stockfish-dev-20261229-8af363cd/stockfish-windows-x86-64-universal.zip`
  - `https://github.com/official-stockfish/Stockfish/releases/download/stockfish-dev-20261229-8af363cd/stockfish-linux-x86-64-universal.tar.gz`

| Asset | Bytes | SHA-256 |
|---|---:|---|
| `stockfish-windows-x86-64-universal.zip` | 101,204,878 | `f54186860c57a50cd9d80dd975185eebaf0d153e2aafe6fbfc7c1b57461c7195` |
| `stockfish-linux-x86-64-universal.tar.gz` | 101,154,259 | `0b2b3c7bb28414ed1ff662e2175b36a06e145dfb9c71119dd281ad8eb72bb406` |
| `stockfish-windows-x86-64-universal.exe` | 145,236,636 | `fd752b941da0bce87eb580b8b35ff412706e869c360e19ea9228e61655bb4a99` |
| `stockfish-linux-x86-64-universal` | 145,208,592 | `873e5e9e483132cba958b79f098acee315cb85eec5183ea537dcf056b428812c` |

- UCI identity verified: `id name Stockfish dev-20261229-8af363cd`; embedded default NNUE `nn-36f9fbc7c134.nnue` (the universal binary runs with `eval_file=""`; no external net file required for SF-dev).
- Option audit: `Threads`, `Hash`, `MultiPV`, `Move Overhead` (default 10), `UCI_ShowWDL`, `SyzygyPath`, `SyzygyProbeDepth` (default 1), `Syzygy50MoveRule` (default true), `SyzygyProbeLimit` (default 7), `EvalFile`; no `Contempt` option.
- **SF19 + new net incompatible:** SF19 accepts `setoption name EvalFile value nn-36f9fbc7c134.nnue` and responds `readyok`, then exits `rc=1` on search (`go depth 8`); Maxxen reports fusion failure. Only the official SF dev binary can use the new net; the `v12_sf19_newnet_eq` control was removed/excluded.

---

## 4. M7 SPRT Results (UHO-200, Pairwise CuteChess, Bounds ±2.944)

### 4.1 SF19-only / SF-only wrapper baselines (v11, commit `a4cd30b`)

All six Kaggle CPU jobs (`enable_gpu=false`, 8 games each, slice s0 `[53,160,27,140]`, internal SF19 wrapped in SF-only hybrid vs opponent SF19 MPV1 no Syzygy, st=1.0, timemargin=20000):

| Job | Internal profile | Opponent | W/D/L | Score | Elo est | CuteChess LLR |
|---|---|---|---:|---:|---:|---:|
| `cpu_sf_plain_eq4t512` | MPV5, ranker OFF, no Syz | SF19 4T/512 MB | 2/2/4 | 0.375 | -88.74 | -0.0849 |
| `cpu_sf_mpv3_mp1raw_eq4t512` | MPV3 + mp1raw w.30, no Syz | SF19 4T/512 MB | 1/3/4 | 0.3125 | -136.97 | -0.1548 |
| `cpu_sf_mpv5_mp1raw_eq4t512` | MPV5 + mp1raw w.25, no Syz | SF19 4T/512 MB | 2/2/4 | 0.375 | -88.74 | -0.0849 |
| `cpu_sf_mpv3_ced_eq4t512` | MPV3 + deep `ced993d2` w.25, no Syz | SF19 4T/512 MB | 1/4/3 | 0.375 | -88.74 | -0.1236 |
| `cpu_sf_plain_wholemachine` | MPV5, ranker OFF, no Syz | SF19 2T/128 MB | 1/4/3 | 0.375 | -88.74 | -0.1236 |
| `cpu_sf_mpv3_ranker_wholemachine` | MPV3 + mp1raw w.30, no Syz | SF19 2T/128 MB | 2/2/4 | 0.375 | -88.74 | -0.0849 |

- Equal-resource v11 total (4 jobs, 32 g): 6W/11D/15L (35.94%, LLR negative across all jobs); whole-machine total (2 jobs, 16 g): 3W/6D/7L (37.5%). Wrapping SF19 in SF-only fusion with MPV/ranker did not beat plain SF19 top-1; all LLRs far inside ±2.944.
- Local SF19-internal slice0 arms (8 g each, Ryzen): `local_sf_only_eq_ranker_syz` 2W/3D/3L (-43.66, LLR -0.0522); `local_sf_only_eq_noranker_syz` 0W/4D/4L (-190.85, LLR -0.3247); `local_sf_only_eq_ranker_nosyz` 1W/4D/3L (-88.74, LLR -0.1236). No positive fusion/ranker uplift over SF19 under SF-only.

### 4.2 SF-only ranker negative result

Dedicated SF-only ranker evaluation (`stage/m5_ranker/sf_only_eval_final.log`; current verified report `models/candidates/sf_only_report.json`, 1,673,365 B, SHA `8c7458cab7b25cafcee0a0651422d952f05dabaa35ecc53eee9e6e0ef0654441` (report_sha256 crosscheck, #89); 13 items archived, `sf_only_archive_log.json`):

| Regime | SF top-1 / no-ranker (`val / old / r3 / all`) | Best candidate (`val / old / r3 / all`) | Finding |
|---|---|---|---|
| `sf5_only` | 0.002222 / 0.002582 / 0.001089 / 0.002256 | `mask_h48_wd005_mse10_s123` (cal): 0.002206 / 0.002587 / 0.001089 / 0.002260 (pure 0.002307) | No test-all improvement; val delta +4e-6 only, old/all slightly worse; do not promote. |
| `sf3_only` | 0.002222 / 0.002582 / 0.001089 / 0.002256 | `h48_wd01_mse05_fw10_s123` (cal): 0.002128 / 0.002838 / 0.001089 / 0.002456 (pure 0.002659) | Overfits val; degrades old/all. |
| `sf2_only` | 0.002222 / 0.002582 / 0.001089 / 0.002256 | `h32_wd01_mse10_fw10_s123` (cal): 0.002147 / 0.002591 / 0.001087 / 0.002263 (pure 0.002574) | No meaningful uplift; old/all not better. |

- Conclusion: no meaningful SF-only ranker uplift over pure SF top-1 + Syzygy. Packaged robust winners had |Δ test_all| ≤ 15e-6 (sf5 mask +4e-6, sf3 h64 +15e-6, sf2 h48 -3e-6), while val-#1 fw10 rows regressed or failed to improve test_all (sf3 `h48_wd01_mse05_fw10` +2.0e-4, sf3 `h32_wd01_mse10_fw10` +2.0e-4, sf2 `h32_wd01_mse10_fw10` cal +7e-6 / raw +4.7e-5) and degraded old sets; paired CIs span 0. `mp1raw` and `ced` rankers are out-of-distribution when Lc0 features are absent (candidate features null/constant). Dedicated SF-only rankers were not promoted; final release profile keeps ranker OFF.

### 4.3 v12 SF-dev initial jobs (commit `73d4909`)

UHO-200 slice0 `[53,160,27,140]`, 8 g per job. Disclosure: internal official SF dev-20261229-8af363cd vs opponent SF19 (SF19-vs-SF19 wrapper control).

| Job (platform) | Internal config | Opponent | W/D/L | Score | Elo est | CuteChess LLR |
|---|---|---|---|---:|---:|---:|
| `cpu_sfdev_eq4t512` (Kaggle CPU) | dev 4T/512 MPV1, ranker off, Syz off | SF19 4T/512 MPV1 | 2/4/2 | 0.500 | 0.00 | -0.0075 |
| `cpu_sfdev_mpv3_ranker_nosyzygy_eq4t512` | dev 4T/512 MPV3 + mp1raw w.30, Syz off | SF19 4T/512 MPV1 | 3/3/2 | 0.5625 | +43.66 | +0.0397 |
| `cpu_sf19_wrapper_control_eq4t512` | internal SF19 4T/512 MPV1, ranker off, Syz off | SF19 4T/512 MPV1 | 1/3/4 | 0.3125 | -136.97 | -0.1548 |
| `cpu_sfdev_wholemachine` | dev 4T/512 MPV1, ranker off, Syz off | SF19 2T/128 MPV1 | 3/4/1 | 0.625 | +88.74 | +0.1080 |
| `cpu_sfdev_mpv3_ranker_wholemachine` | dev 4T/512 MPV3 + mp1raw w.30, Syz off | SF19 2T/128 MPV1 | 4/3/1 | 0.6875 | +136.97 | +0.1417 |
| `local_sfdev_eq4t512_pure` (Ryzen) | dev 4T/512 MPV1, ranker off, Syz off | SF19 4T/512 MPV1 | 4/1/3 | 0.625 | +43.66 | +0.0296 |
| `local_sfdev_mpv3_ranker_syz` (Ryzen) | dev 4T/512 MPV3 + mp1raw w.30 + Syz 5-piece | SF19 4T/512 MPV1 no-Syz | 3/4/1 | 0.625 | +88.74 | +0.1080 |

All LLRs inside ±2.944 → directional only; no strength claim.

### 4.4 v13 long CPU SF-dev SPRT (commit `73d4909`; 4 kernels / 12 jobs / 96 g; slices s0..s28)

Kernels: 2×8 g dev MPV1 eq4t512 + 1×8 g control per kernel (2 wrapper-control kernels, 2 whole-machine kernels). Pooled summary `v13_sfdev_pooled_summary.json` (6,989 B, SHA `af7e2f155597...`, archived `sprt-m7-cpu-sfdev-v13-pooled`, verifier PASS #410). 8 slices s0..s28 = 32 distinct UHO openings, 0 FEN overlaps; 0 warnings/forfeits.

| Pool | W/D/L | Score | Elo [95% CI] | Pooled CuteChess BayesElo LLR |
|---|---:|---:|---|---:|
| **v13 main dev eq4t512 (64 g, s0..s28)** | **21/36/7** | **60.94%** | **+77.25 [+22.48, +136.12]** | **+0.9370** |
| v13 wrapper control SF19-vs-SF19 (16 g) | 2/13/1 | 53.13% | +21.74 [-54.06, +99.70] | +0.0970 |
| v13 wholemachine dev (16 g, opp SF19 2T/128) | 3/10/3 | 50.00% | 0.00 [-111.33, +111.33] | -0.0181 |
| v13+v12 pure dev eq (72 g; s0 repeated) | 23/40/9 | 59.72% | +68.43 [+16.03, +124.12] | +0.8927 |
| v13+v12 all dev eq (80 g; s0 repeated) | 26/43/11 | 59.38% | +65.92 [+15.07, +119.76] | +0.9075 |
| v13+v12 wrapper control (24 g) | 3/16/5 | 45.83% | -29.02 [-114.00, +52.57] | -0.1968 |
| v13+v12 wholemachine (32 g) | 10/17/5 | 57.81% | +54.74 [-27.30, +143.45] | +0.2824 |

Per-slice v13 main dev: s0 4/4/0 (+190.85, +0.3052), s4 2/6/0 (+88.74, +0.2177), s8 2/6/0 (+88.74, +0.2177), s12 3/4/1 (+88.74, +0.1080), s16 2/5/1 (+43.66, +0.0605), s20 4/3/1 (+136.97, +0.1417), s24 2/3/3 (-43.66, -0.0522), s28 2/5/1 (+43.66, +0.0605). LLR +0.937 is inside ±2.944 → directional positive only, no strength claim.

### 4.5 v14 SF-dev continuation (commit `73d4909`; 4 kernels / 16 jobs / 128 g; slices s32..s76)

Plan `gpu_sprt_v14_sfdev_cont_plan.json` (SHA `ecd23fe2...`; 16/16 dry-run; verifier PRE-AUDIT PASS #399/#400). Fresh slices s32..s76 = 48 distinct new openings, 0 overlap s0..s28. Arms: main dev eq4t512 96 g + wrapper control 32 g. Each job 8 g, st=1.0, timemargin=20000, concurrency=1, SF 4T/512 MB MPV1 MO30, ranker off, Syzygy off; opponent SF19 4T/512 MB MPV1 no Syzygy.

Verified jobs (k0, k1, k2, k3; verifier PASS #420/#425/#441/#448):

| Kernel / job | Slice | W/D/L | Elo | CuteChess LLR |
|---|---|---:|---:|---:|
| k0 dev s32 | s32 `[163,102,1,152]` | 3/3/2 | +43.66 | +0.0397 |
| k0 dev s36 | s36 `[18,130,73,148]` | 3/3/2 | +43.66 | +0.0397 |
| k0 dev s40 | s40 `[68,78,128,109]` | 3/4/1 | +88.74 | +0.1080 |
| k0 wrapper s32 (internal SF19) | s32 | 3/1/4 | -43.66 | -0.0389 |
| k1 dev s44 | s44 `[192,188,143,21]` | 4/1/3 | +43.66 | +0.0296 |
| k1 dev s48 | s48 `[29,9,3,132]` | 4/1/3 | +43.66 | +0.0296 |
| k1 dev s52 | s52 `[65,20,184,10]` | 3/4/1 | +88.74 | +0.1080 |
| k1 wrapper s44 (internal SF19) | s44 | 4/3/1 | +136.97 | +0.1417 |
| k2 dev s56 | s56 `[93,106,39,136]` | 3/2/3 | 0.00 | -0.0053 |
| k2 dev s60 | s60 `[120,177,191,5]` | 2/5/1 | +43.66 | +0.0605 |
| k2 dev s64 | s64 `[50,183,95,170]` | 4/3/1 | +136.97 | +0.1417 |
| k2 wrapper s56 (internal SF19) | s56 | 2/4/2 | 0.00 | -0.0075 |
| k3 dev s68 | s68 `[111,59,56,43]` | 3/3/2 | +43.66 | +0.0397 |
| k3 dev s72 | s72 `[135,157,52,190]` | 1/5/2 | -43.66 | -0.0795 |
| k3 dev s76 | s76 `[40,158,176,154]` | 4/3/1 | +136.97 | +0.1417 |
| k3 wrapper s68 (internal SF19) | s68 | 2/4/2 | 0.00 | -0.0075 |

Pooled summary `v14_sfdev_pooled_summary.json` (12,948 B, SHA `612d82c7fee19f7b3cf75d314beeffba07d2d0ea99b31a35559bc29cba5406b1`, archived `sprt-m7-cpu-sfdev-v14-pooled`; verifier PASS #448/#450; 20 slices s0..s76 = 80 distinct openings, 0 overlaps; wholemachine combo keys renamed to actual 16g/32g):

| Pool | W/D/L | Score | Elo [95% CI] | Pooled CuteChess BayesElo LLR |
|---|---:|---:|---|---:|
| v14 main dev eq4t512 (96 g, s32..s76) | 37/37/22 | 57.81% | +54.74 [+0.61, +111.65] | +0.6480 |
| v14 wrapper control SF19-vs-SF19 (32 g) | 11/12/9 | 53.13% | +21.74 [-75.86, +123.00] | +0.0699 |
| **v13+v14 main dev eq4t512 (160 g, s0..s76)** | **58/73/29** | **59.06%** | **+63.68 [+24.41, +104.63]** | **+1.4629** |
| v13+v14 wrapper control (48 g) | 13/25/10 | 53.13% | +21.74 [-47.05, +92.30] | +0.1366 |
| v12+v13+v14 wrapper control (56 g) | 14/28/14 | 50.00% | 0.00 [-65.70, +65.70] | -0.0472 |
| v12 pure + v13+v14 main (168 g; s0 repeated) | 60/77/31 | 58.63% | +60.58 [+22.30, +100.38] | +1.4576 |
| v12 all dev + v13+v14 main (176 g; s0 repeated) | 63/80/33 | 58.52% | +59.81 [+22.26, +98.79] | +1.4936 |
| v12+v13+v14 wholemachine (32 g; opp SF19 2T/128) | 10/17/5 | 57.81% | +54.74 [-27.30, +143.45] | +0.2824 |

- v13+v14 wholemachine 16 g: 3/10/3 (50.00%, LLR -0.0181). v14 main 96 g LLR +0.648; v13+v14 main 160 g LLR +1.463 (inside ±2.944 → superseded by v15/v16 crossing below).

### 4.6 v15 SF-dev continuation (complete; commit `73d4909`; 4 kernels / 16 jobs / 128 g; slices s80..s124)

Plan `gpu_sprt_v15_sfdev_cont_plan.json` (SHA `6621F2C6...`; spec `24804816...`; 16/16 dry-run; verifier PRE-AUDIT PASS #427/#429). Final pooled summary `v15_sfdev_pooled_summary.json` (22,464 B, SHA `1c50d965cc6547ccf29c78a2871c6c5b56fb649dbad9f953a82966e2cca44827`, archived `sprt-m7-cpu-sfdev-v15-pooled`; verifier PASS #482; 32 slice starts s0..s124 = 128 distinct UHO openings, 0 overlaps; 0 warnings/forfeits).

| Pool | W/D/L | Score | Elo [95% CI] | Pooled CuteChess BayesElo LLR |
|---|---:|---:|---|---:|
| v15 main dev eq4t512 (96 g, s80..s124) | 35/41/20 | 57.81% | +54.74 [+2.54, +109.52] | +0.6974 |
| v15 wrapper control SF19-vs-SF19 (32 g) | 7/18/7 | 50.00% | 0.00 [-82.41, +82.41] | -0.0310 |
| **v13+v14+v15 main dev eq4t512 (256 g, s0..s124)** | **93/114/49** | **58.59%** | **+60.31 [+28.88, +92.76]** | **+2.1562** |
| v12 pure + v13..v15 main (264 g; s0 repeated) | 95/118/51 | 58.33% | +58.45 [+27.53, +90.32] | +2.1530 |
| v12 all dev + v13..v15 main (272 g; s0 repeated) | 98/121/53 | 58.27% | +58.01 [+27.49, +89.46] | +2.1900 |
| v13+v14+v15 wrapper control (80 g) | 20/43/17 | 51.88% | +13.03 [-39.16, +65.83] | +0.1131 |
| v12..v15 wrapper control (88 g) | 21/46/21 | 50.00% | 0.00 [-50.80, +50.80] | -0.0772 |

Per-slice v15 main dev (verifier PASS #467/#478/#482/#461): s80 4/2/2 (+0.0742), s84 3/2/3 (-0.0053), s88 4/2/2 (+0.0742), s92 2/6/0 (+0.2177), s96 2/5/1 (+0.0605), s100 4/2/2 (+0.0742), s104 3/3/2 (+0.0397), s108 3/4/1 (+0.1080), s112 2/4/2 (-0.0075), s116 3/5/0 (+0.2709), s120 2/4/2 (-0.0075), s124 3/2/3 (-0.0053). LLR +2.156 still inside ±2.944 → v16 needed.

### 4.7 v16 SF-dev continuation & SPRT +2.944 crossing (commit `73d4909`; 4 kernels / 16 jobs / 128 g; slices s128..s172)

Plan `gpu_sprt_v16_sfdev_cont_plan.json` SHA `5C1B4257F91375485722D8758203AAF10E3FB4FC0ACC49C881FA0CC5CC69144E`; spec `4B1E68DF...`; 16/16 dry-run; verifier PRE-AUDIT PASS #462 (plan + staged kernels). 4 kernels × (3 dev + 1 wrapper) × 8 g = 128 g; slices s128/132/136 (k0, acc1), s140/144/148 (k1, acc1), s152/156/160 (k2, acc2), s164/168/172 (k3, acc2). Verifier PASS k2 #490, k0 #492, k3 log #140 / board #497 (24/24 H manifests verified, H total 1061; independent recompute confirmed interim 328 g 119/150/59, +64.28 [+36.82, +92.56], LLR +3.044082 ≥ +2.944), and k1 + final 352 g/360 g pool log #143 / board #518 (24/24 H manifests, H total 1086; independent recompute exact). Note e.g. #491 printed v15-main CI [+0.61,+111.65] (v14's CI) — JSON has correct v15-main CI [+2.54,+109.52] (#482).

Verified v16 jobs (all 4 kernels, 16 jobs / 128 g, verifier PASS #490/#492/#497/#518):

| Kernel / job | Slice | W/D/L | Elo | CuteChess LLR |
|---|---|---:|---:|---:|
| k0 dev s128 | s128 `[166,87,150,116]` | 3/4/1 | +88.74 | +0.1080 |
| k0 dev s132 | s132 `[129,42,0,30]` | 4/2/2 | +88.74 | +0.0742 |
| k0 dev s136 | s136 `[182,35,64,24]` | 4/0/4 | 0.00 | -0.0042 |
| k0 wrapper s128 | s128 | 2/4/2 | 0.00 | -0.0075 |
| k1 dev s140 | s140 `[67,55,103,173]` | 2/4/2 | 0.00 | -0.0075 |
| k1 dev s144 | s144 `[37,76,141,127]` | 2/6/0 | +88.74 | +0.2177 |
| k1 dev s148 | s148 `[88,97,194,28]` | 2/6/0 | +88.74 | +0.2177 |
| k1 wrapper s140 | s140 | 3/3/2 | +43.66 | +0.0397 |
| k2 dev s152 | s152 `[70,153,51,165]` | 2/6/0 | +88.74 | +0.2177 |
| k2 dev s156 | s156 `[114,142,17,113]` | 1/6/1 | 0.00 | -0.0125 |
| k2 dev s160 | s160 `[133,100,115,155]` | 3/5/0 | +136.97 | +0.2709 |
| k2 wrapper s152 | s152 | 1/6/1 | 0.00 | -0.0125 |
| k3 dev s164 | s164 `[89,179,164,22]` | 3/3/2 | +43.66 | +0.0397 |
| k3 dev s168 | s168 `[145,137,72,108]` | 3/5/0 | +136.97 | +0.2709 |
| k3 dev s172 | s172 `[96,175,46,180]` | 3/5/0 | +136.97 | +0.2709 |
| k3 wrapper s164 | s164 | 4/1/3 | +43.66 | +0.0296 |

Per-slice k1 main dev: s140 2/4/2 (-0.0075), s144 2/6/0 (+0.2177), s148 2/6/0 (+0.2177); wrapper s140 3/3/2 (+0.0397).

**FINAL v16 pooled summary** (`v16_sfdev_pooled_summary.json` 27,087 B, SHA `ebe7f130493e5123d1ec911778b35cfcd6f3142db828ce610ccb10007e81b702`; H manifest `sprt-m7-cpu-sfdev-v16-pooled` verified rc=0; 44 slice starts s0..s172 = 176 distinct UHO openings, 0 FEN overlaps; s176..s196 unused; verifier PASS #518):

| Pool | W/D/L | Score | Elo [95% CI] | Pooled CuteChess BayesElo LLR | Bounds ±2.944 |
|---|---:|---:|---|---:|---|
| v16 main dev eq4t512 (96 g, s128..s172) | 32/52/12 | 60.42% | +73.46 [+27.43, +122.19] | +1.2565 | inside |
| v16 wrapper control SF19-vs-SF19 (32 g) | 10/14/8 | 53.13% | +21.74 [-70.65, +117.40] | +0.0773 | inside |
| **v13..v16 main dev eq4t512 (352 g, s0..s172)** | **125/166/61** | **59.09%** | **+63.88 [+37.74, +90.76]** | **+3.3415** | **CROSSED +2.944** |
| v12 pure + v13..v16 main (360 g; s0 repeated) | 127/170/63 | 58.89% | +62.43 [+36.58, +88.98] | +3.3330 | crossed |
| v12 all dev + v13..v16 main (368 g; s0 repeated) | 130/173/65 | 58.83% | +62.02 [+36.40, +88.32] | +3.3665 | crossed |
| v13..v16 wrapper control SF19-vs-SF19 (112 g) | 30/57/25 | 52.23% | +15.52 [-29.76, +61.34] | +0.1970 | inside |
| v12..v16 wrapper control (120 g) | 31/60/29 | **50.83%** | +5.79 [-38.49, +50.27] | +0.0144 | calibrated ~50% |
| v12..v16 wholemachine (32 g; opp 2T/128) | 10/17/5 | 57.81% | +54.74 [-27.30, +143.45] | +0.2824 | inside |

- Per embedded stop rule: **no v17 pushed**; spare slices s176..s196 (24 openings, positions 176..199) remain unused, so v13..v16 cover 44 slice starts s0..s172 = 176 distinct UHO openings with 0 FEN overlaps. The interim 328 g crossing (+3.0441) occurred while k1 was still running; k1 completed cleanly (94m31s, 32 g) and strengthened the final 352 g pool to **LLR +3.3415** (360 g with v12 pure: +3.3330).
- This H1 acceptance applies strictly to **internal official Stockfish dev-20261229-8af363cd (4T/512 MB MPV1 MO30, ranker off, Syzygy off) vs opponent official Stockfish 19 (4T/512 MB MPV1, no Syzygy)** at st=1.0 on Kaggle 4 vCPU, UHO-200 seed 20261229 slices s0..s172. Different Stockfish versions (newer official dev build vs SF19); not same-version, not full LTC, not vs full-strength Leela/full Syzygy Stockfish.

---

## 5. Local Syzygy Arm & Profile Selection (Ryzen 5 5600GT)

All local jobs: internal official **SF dev-20261229-8af363cd** 4T/512 MB, `move_overhead_ms=30`, 5-piece Syzygy (`bench/syzygy`) Maxxen-only vs opponent **SF19** 4T/512 MB MPV1 **without** Syzygy (arm definition; asymmetry disclosed); `st=1.0`, `timemargin=20000`, UHO-200 seed 20261229 slices s0..s28.

### 5.1 Chosen profile A — dev MPV1 + Syzygy, ranker OFF (64 g, s0..s28)

Pooled summary `stage/m5_sprt/local_sf_only/local_sfdev_mpv1_syz_pooled_summary.json` (93,154 B, SHA `2ec821706fbf342a83f1037fe93e4f9a25ee5ce6ec603b030cef1616d612047a`; H manifest `sprt-m7-local-sfdev-mpv1-syz-pooled`, 64 rows; verifier PASS #415):

- **22W/31D/11L (58.59%)**, Elo **+60.31** CI95 [-0.10, +124.61], pooled CuteChess BayesElo **LLR +0.578916** (inside ±2.944 → directional only, no strength claim; CI includes 0).
- Per-slice W/D/L (LLR): s0 3/4/1 (+0.108), s4 3/3/2 (+0.040), s8 2/6/0 (+0.218), s12 3/4/1 (+0.108), s16 3/4/1 (+0.108), s20 3/1/4 (-0.039), s24 2/5/1 (+0.060), s28 3/4/1 (+0.108).
- Hybrid logs: 5,645 records, `syzygy_used` 772 (13.68%), `ranker_used` 0, all `w_sf=1.00 w_lc0=0.00`, all Lc0 candidate fields null, 0 schema errors.

### 5.2 Paired 40 g comparison (slices s0..s16): MPV1+Syzygy vs MPV3+mp1raw+Syzygy

Summary `stage/m5_sprt/local_sf_only/local_sfdev_mpv1_vs_mpv3ranker_pooled_comparison.json` (95,584 B, SHA `f1d6c6076cf83c1500f96f5b2a25d4b555571c7aaf516553b5d131bb36e8a50c`, errata-corrected after verifier #435; verified PASS #437 entry #114):

| Arm | W/D/L (40 g) | Score | Elo [95% CI] | Pooled CuteChess LLR | Notes |
|---|---:|---:|---|---:|---|
| **A: dev MPV1 + Syzygy, ranker OFF** | **14/21/5** | **61.25%** | **+79.53 [+7.14, +159.55]** | **+0.543921** | 3,446 recs; ranker 0; `syz_used` 402; non-top-1 overrides 0 |
| B: dev MPV3 + mp1raw w.30 + Syzygy | 14/14/12 | 52.50% | +17.39 [-71.36, +108.51] | +0.062160 | 3,835 recs; fusion `ranker_used` 3,001 (78.25%); `syz_used` 834 (21.75%); 338 non-top-1 overrides |

- Per-slice: s0 A 3/4/1 vs B 3/4/1; s4 A 3/3/2 vs B 1/5/2; s8 A 2/6/0 vs B 3/3/2; s12 A 3/4/1 vs B 4/1/3; s16 A 3/4/1 vs B 3/1/4.
- Paired A−B across 40 opening-color pairs: mean +0.0875, SE 0.0534, CI95 [-0.0171, +0.1921]; A better on 13, B on 6, 21 tied. Same wins (14), but A loses 5 vs B's 12 (A converts more draws).
- `mp1raw` is OOD under SF-only (trained with Lc0 features); B's candidate-level `ranker_used` flags remained true on Syzygy-override moves, so the summary was corrected to count fusion-level `ranker_used` strictly: 3,001/3,835 (78.25%), `syz_used` 834/3,835 (21.75%) — mutually exclusive.

**Selection:** profile A (dev MPV1 + Syzygy, ranker OFF) is the cleanest and directionally strongest local profile; all LLRs remain inside ±2.944 → no strength claim, selection is directional.

### 5.3 Extended local arm — final 160 g (slices s0..s76, 20 jobs)

Full local arm submitted summary `stage/m5_sprt/local_sf_only/local_sfdev_mpv1_syz_pooled_summary_160g.json` (176,389 B, SHA `2276be831ee3d0d1913d13d5e6850c5829e190ec2dd9e33ab0b74578e0b6f806`; H manifest `sprt-m7-local-sfdev-mpv1-syz-pooled-160g`, 160 rows; verifier PASS #494):

- **50W/77D/33L (55.31%)**, Elo **+37.05** CI95 [-1.56, +76.60], pooled BayesElo **LLR +0.8238** (inside ±2.944, CI includes 0 → directional only, no strength claim).
- Per-slice continuation s32..s76: s32 3/2/3 (-0.0053), s36 3/4/1 (+0.1080), s40 3/2/3 (-0.0053), s44 2/3/3 (-0.0522), s48 3/4/1 (+0.1080), s52 0/7/1 (-0.1763), s56 2/6/0 (+0.2177), s60 2/5/1 (+0.0605), s64 2/4/2 (-0.0075), s68 2/5/1 (+0.0605), s72 3/2/3 (-0.0053), s76 3/2/3 (-0.0053).
- Hybrid logs across all 20 jobs: **14,312 recs**, 0 schema errors, 0 non-null Lc0 cands, `ranker_used` 0, `syzygy_used` **2,331 (16.3%)**, all `w_sf=1.00 w_lc0=0.00`. 80 distinct opening FENs, 0 overlaps.
- Intermediate 112 g summary (s0..s52): 36W/53D/23L, +40.51 [-5.98, +88.50], LLR +0.6290 (`local_sfdev_mpv1_syz_pooled_summary_112g.json`, 134,756 B SHA `1285e799...`, verifier PASS #474); 64 g summary (s0..s28): 22W/31D/11L, +60.31, LLR +0.579 (#415). 160 g is the final local arm; spare local slices s80..s196 remain unused.

---

## 6. Final SF-Only Release Verification

- **`scripts/fetch_stockfish_dev.py` unit checks** (`stage/opt` scratch test): constants exact, `engines/stockfish-19/` guard rejects SF19 path, archive SHA mismatch rejected, Linux tar member extraction + binary SHA `873e5e9e...` OK, Windows zip member extraction + binary SHA `fd752b94...` OK → `FETCH_SCRIPT_UNIT_PASS`.
- **Real download install (Windows):** script downloaded `stockfish-windows-x86-64-universal.zip` (96.5 MiB, 28 s), verified archive SHA `f5418686...`, extracted `stockfish-windows-x86-64-universal.exe` SHA `fd752b94...`, installed `D:\MAXXENCHESS\engines\stockfish-dev\stockfish.exe`, verified UCI `id name Stockfish dev-20261229-8af363cd`; idempotent re-run verified installed SHA + UCI without re-downloading. SF19 binary untouched (`engines/stockfish-19/stockfish.exe` SHA `45bc8e49...`).
- **Build & tests (staged files on `73d4909`, run on quiet CPU 2026-12-30 ~06:40–06:42 local IST / 01:10–01:12 UTC):**
  - `cmake --build build` → exit 0 (incremental rebuild of `maxxen_config_uci_tests.exe`; production `maxxen-1.0.0.exe` unchanged SHA `B10FE426...`).
  - `build/maxxen_config_uci_tests.exe` → `CONFIG_UCI_UNIT_TESTS_PASS checks=106` (includes `config/maxxen_sf_dev.toml`: dev path, 4T/512 MB MPV1 MO30, 5-piece Syzygy probe_depth=1/50move=1, lc0 off, hybrid, ranker off w=0.0, log flags).
  - `build/maxxen_fusion_tests.exe` → `FUSION_UNIT_TESTS_PASS`, `RANKER_UNIT_TESTS_PASS latency_ms=0.0034682 version=2`, `SYZYGY_UNIT_TESTS_PASS`.
  - `python tests/test_m4_end_to_end.py --skip-match` → PASS in 10.18 s (parity 80 recs/443 cands `max_abs_diff=4.985e-12`, mismatches=0).
  - `python tests/test_run_sprt_config.py` → `RUN_SPRT_CONFIG_UNIT_TESTS_PASS`; `python tests/test_run_sprt_llr.py` → `RUN_SPRT_LLR_UNIT_TESTS_PASS`.
  - `python tests/test_m1_uci.py` → PASS 7/7 in 15.38 s (incl. 2-game CuteChess match 6.1 s); `python tests/test_m2_fusion.py` → PASS 4/4 in 15.92 s (SF19-only SPRT smoke 10.4 s).
- **Local UCI & 2-game CuteChess smoke with `config/maxxen_sf_dev.toml`** (`stage/opt/verify_m7_release_local.py`, quiet CPU 2026-12-30 ~06:40–06:42 local IST / 01:10–01:12 UTC; artifacts `bench/results/_local_m7_release_smoke`, `stage/opt/m7_release_local_tests.json`, `stage/opt/m7_release_local_smoke_pass.log`): **`M7_RELEASE_LOCAL_SMOKE_PASS`**
  - Startpos UCI: rc=0, `bestmove e2e4 ponder c7c5`, telemetry `engine=stockfish primary=stockfish mode=hybrid ... time_ms=300 mode=level2 class=opening src=stockfish disagree=0 reason=none w_sf=1.00 w_lc0=0.00 ranker=0 w_rank=0.00 syz=0 chosen=e2e4 merged=1`; stderr only `[maxxen] syzygy loaded: D:\MAXXENCHESS\bench\syzygy max_pieces=5`; no `ranker loaded`, no lc0 stderr lines or child process.
  - 3-piece endgame TB FEN `8/8/8/8/8/4k3/4P3/4K3 w - - 0 1`: rc=0, `bestmove e1f1 ponder e3e4`, telemetry `... w_sf=1.00 w_lc0=0.00 ranker=0 w_rank=0.00 syz=1 chosen=e1f1 merged=1` (root Syzygy probing active).
  - 2-game CuteChess smoke (base `config/maxxen_sf_dev.toml` + `--internal-sf-exe engines/stockfish-dev/stockfish.exe` vs SF19 4T/512 MB MPV1 no-Syzygy, `st=0.05`, `timemargin=20000`, dev_16 slice `[6]`): 2/2 games, **1W/1D/0L**, 20.46 s, 186 hybrid records, `bad_weights=[]`, `ranker_used_moves=0`, `lc0_cand_nonnull=0`, stderr only syzygy loaded, no lc0/ranker lines, `opp_syzygy_in_cmd=false`; generated config preserves `enabled=false` lc0/ranker, `mode="hybrid"`, dev path, `multipv=1`, ranker weight 0.0, `syzygy_dir="bench/syzygy"`, `syzygy_probe_depth=1`, `syzygy_50move_rule=1`.

---

## 7. Honest Caveats & Open Items

- **Disclosure — internal SF dev vs opponent SF19:** all dev-arm comparisons run internal official **Stockfish dev-20261229-8af363cd** against opponent official **Stockfish 19** (not same-version). The SPRT H1 acceptance (final pooled v13..v16 main 352 g, +63.88 Elo, LLR +3.3415 ≥ +2.944; 360 g with v12 pure +3.3330) applies to this documented equal-resource profile only: 1 s/move, UHO-200 seed 20261229 slices s0..s172 (176 distinct openings, 0 overlaps, no Syzygy on either side), 4T/512 MB MPV1 MO30, ranker off, on Kaggle 4 vCPU. It reflects at minimum an official Stockfish version difference (newer dev build vs SF19); it is **not** a claim that MAXXEN fusion beats same-version Stockfish or full-strength Leela/full-LTC Stockfish. Wrapper control arms calibrate pairing: v13..v16 wrapper 112 g is 30W/57D/25L (52.23%, LLR +0.1970) and v12..v16 wrapper 120 g is 31W/60D/29L (50.83%, LLR +0.0144).
- **SPRT crossing & scope:** final pooled v13..v16 main dev-eq 352 g reached **59.09%, +63.88 Elo CI95 [+37.74, +90.76], CuteChess BayesElo LLR +3.3415**, crossing +2.944 per the embedded stop rule (interim 328 g +3.0441 at #495/#496/#497; final k1 addendum #513/#518; no v17 pushed, spare s176..s196 unused). Local 160 g Syzygy arm (Maxxen-only 5-piece vs opponent no-Syzygy) is +37.05 Elo, LLR +0.824 (inside ±2.944, CI includes 0 → directional only); local paired 40 g comparison LLRs are +0.544 vs +0.062 (directional only). The 160 g local arm and the 352 g Kaggle kernel arm are separate arms and are not pooled together.
- **Syzygy asymmetry:** local arm A/B and v12 local jobs use 5-piece Syzygy on Maxxen only vs opponent SF19 no-Syzygy; this is an arm definition, and Syzygy root fusion (`syz_used`) accounts for 16.3% of moves across the 160 g local arm (13.7% in the 64 g subset), not a pure-strength measure. Kaggle CPU arms (v11/v12/v13/v14/v15/v16) have Syzygy OFF on both sides.
- **Resource fairness:** Kaggle kernels use 4 vCPU 2.00–2.20 GHz with `concurrency=1`; equal-resource arms are 4T/512 MB MPV1 vs SF19 4T/512 MB MPV1, with `move_overhead_ms=30`. Wrapper control v11 had 35.9% for SF19-internal SF-only fusion, showing fusion/wrapper overhead does not inflate results. Local Ryzen runs 4T+4T on 6C/12T, a CPU-contention caveat; `timemargin=20000` and quiet CPU were required to avoid OS-contention timeouts.
- **8-game jobs:** per-slice n=8 is noisy (Elo CI ±~200); pooled slices (v13 64 g, v14 96 g, v15 96 g, v16 96 g main, local 160 g) give meaningful direction. Negative slices are reported honestly: e.g. v13 s20 was 4W/3D/1L (+136.97, LLR +0.1417) while local MPV1+Syzygy s20 was 3W/1D/4L (-43.66, LLR -0.0389); v14 dev s72 was 1/5/2 (-43.66, LLR -0.0795); local s52 was 0W/7D/1L (-43.66, LLR -0.1763).
- **SF19 + new net incompatible:** `EvalFile` new-net control on SF19 fails on search (`rc=1`); only the official SF dev binary works with the new NNUE.
- **SF-only ranker negative result:** existing rankers (`mp1raw`, `ced`) are OOD under Lc0-absent features; dedicated SF-only training gave no meaningful test-all improvement and is not promoted. Final profile keeps ranker OFF.
- **Protected defaults untouched:** `config/maxxen.toml` (`A4FEC30B...`), `config/maxxen_gpu.toml` (`52F9AF1A...`), `config/baselines.lock` (`ACE8C5EE...`), `models/maxxen1.0.0.ranker` (`4C5E99A1...`), `models/maxxen1.0.0.deep_bt4.ranker` (`CED993D2...`), `config/maxxen_sf.toml` (`1326E071...`) remain unchanged. SF-only release files are committed/pushed only after final verifier PASS.
