# M5 Report — Flywheel, Tuning, BT4 CUDA Labeling, SPRT Suite & UCI Option Fix

**Milestone:** M5 core complete (BT4 CUDA Lc0 verified on Kaggle T4; 3,986 T1 + 3,986 BT4 oracle-feature records; ranker flywheel/tuning/calibration/BT4 retrain archived; SPRT suite through 2-game GPU v2 validation + 6+4-game GPU `cuda-fp16` v3 matches; `MiniBatchSize`→`MinibatchSize` bug fixed and verified; regression suite ALL PASS)
**Date (UTC):** 2026-12-28 / 2026-12-29
**Status:** All M5 runs complete; pending only coordinator commit/archival (final report + README ready). Deployed `models/maxxen1.0.0.ranker` (SHA-256 `4c5e99a1...`) and `config/maxxen.toml` defaults remain held/unchanged. Working-tree changes (`src/uci_engine.cpp`, `scripts/run_sprt.py`, `scripts/oracle_label.py`, `scripts/label_lc0.py`, `README.md`, etc.) are not committed/pushed.

---

## 1. Hardware & Resource Profiles

| Environment | CPU / RAM / Disk | GPU / CUDA | Toolchain / Key Notes |
|---|---|---|---|
| Local Windows (`D:\MAXXENCHESS`) | Ryzen 5 5600GT (6C/12T, AVX2), 7.4 GB RAM | AMD Radeon iGPU (no CUDA) | Bundled CMake 4.5.2, Ninja 1.13.2, MinGW-w64 GCC 16.2.0; local Lc0 `onnx-cpu` T1-256x10 (`v0.33.0-rc0`) |
| Kaggle Linux CPU (`frmaxxen/maxxen-linux-smoke`, `frmaxxen/maxxen-sprt`) | Linux 6.18.67+ x86_64 (glibc 2.39), 4 vCPU Xeon @ 2.20 GHz (2C/2T), 32,869,164 kB RAM (~31.3 GiB) | None | Python 3.13, GCC 13.3.0, CMake 3.31.10, Ninja 1.13.2 |
| Kaggle GPU (`frmaxxen/lc0-cuda-build-test`, `frmaxxen/maxxen-bt4-label`, `frmaxxen/maxxen-gpu-sprt`) | Linux 6.18.67+ x86_64 (glibc 2.39), 4 vCPU Xeon @ 2.00 GHz (2C/2T), 32,869,164 kB RAM (~31.3 GiB) | Tesla T4 15,360 MiB (driver 580.178.04, CUDA 13.0 V13.0.88; Lc0 reports 14.5622 GiB, compute 7.5) | Python 3.13.16, GCC 13.3.0, CMake 3.31.10, Ninja 1.13.2, Meson 1.13.1; `cuda-fp16` probe 751 nps vs `onnx-cuda` 504 nps |
| Colab probe (`notebooks/empty.ipynb`, MCP bridge) | Ubuntu 24.04.5 LTS (Linux 6.6.159+), 2 vCPU Xeon @ 2.20 GHz, 13,286,932 kB RAM (~12.7 GiB), 115.66 GB overlay (115.55 GB free) | **CPU-only runtime**: `COLAB_IMAGE_TYPE=cpu`, `COLAB_GPU=""`, no `/dev/nvidia*`, no `nvidia-smi`/`nvcc`, `torch 2.14.1+cpu` | Python 3.13.18; MCP bridge connected (8 tools). User T4 runtime switch requested; Kaggle GPU is the proven CUDA path. |

---

## 2. M5 Components

| Component / Path | Responsibility |
|---|---|
| `scripts/colab_mcp_bridge.py`, `scripts/colab_mcp_client.py`, `notebooks/colab_lc0_cuda.ipynb` | Localhost HTTP↔stdio bridge for official `colab-mcp` (HTTP `127.0.0.1:18765`, `/status`, `/rpc`) and CLI for notebook cell read/write/run. |
| `kaggle/maxxen_linux_smoke/` (`frmaxxen/maxxen-linux-smoke`) | Kaggle CPU Linux smoke: builds MAXXEN, verifies SF19 Linux+NNUE and CuteChess 1.5.1 clean-lib wrapper, runs 2-game `sf_baseline`. |
| `kaggle/lc0_cuda_test/` (`frmaxxen/lc0-cuda-build-test`), `scripts/kaggle_run_lc0_test.py`, `scripts/kaggle_watch_lc0.py` | Kaggle T4 CUDA Lc0 build & BT4-it332 backend verification (pinned commit `fbe586b6`, ORT CUDA13, meson/ninja, SHA-256 + gzip check). |
| `kaggle/maxxen_bt4_label/` (`frmaxxen/maxxen-bt4-label`), `stage/colab_cuda_m5/watch_bt4_kernel.py` | Kaggle T4 BT4 CUDA MultiPV labeling pipeline (`label_lc0.py`) over SF-labeled shards; non-repushing watcher with output/log download. |
| `scripts/oracle_label.py`, `scripts/label_lc0.py` | Cross-platform oracle/Lc0 labeling scripts: `MAXXEN_HOME`, `MAXXEN_SF_EXE`/`--sf-exe`, `MAXXEN_SYZYGY_DIR`/optional `--syzygy-dir`, conditional `tools/pylibs`, inherited worker stderr, `--worker-timeout`. Windows defaults preserved. |
| `kaggle/maxxen_sprt/m5_sprt.py` (`frmaxxen/maxxen-sprt`), `scripts/kaggle_sprt_runner.py`, `scripts/kaggle_run_kernel.py` | Reusable single-file Kaggle SPRT/match runner (CPU, optional Lc0 CPU build, spec injection, archive/download). |
| `stage/m5_sprt/gpu_kernel_maxxen_vs_lc0/`, `stage/m5_sprt/gpu_kernel_maxxen_vs_lc0_v3/` (`frmaxxen/maxxen-gpu-sprt`) | Kaggle T4 GPU SPRT/match kernels: builds pinned Lc0 CUDA/ONNX + BT4, SF19 Linux+NNUE, CuteChess, MAXXEN; v2 functional 2-game validation (`onnx-cuda`); v3 `cuda-fp16` + MinibatchSize fix (6+4-game GPU functional PASS). |
| `stage/m5_ranker/{m5_cal_train.py, m5_cal_round2.py, cal_explore.py, m5_bt4_retrain.py}` | Flywheel round, val-only affine logit calibration folded into `W2/b2`, MSE/wd variants, BT4 evaluation/retrain pipeline. |
| `stage/m5_tuning/{tune_fusion.py, m5_sweep_blend_analysis.py, m5_bt4_blend_analysis.py}` | Val-only 81-cell fusion grid (`weight_ranker` × `confidence_fallback_threshold`), phase/tactical simulations, T1/BT4 blend analysis. |
| `docs/M5_REPORT.md` | This report (new untracked draft). |

---

## 3. Kaggle T4 CUDA Lc0 Verification & Probes

- **Kernel:** `frmaxxen/lc0-cuda-build-test` (private, `enable_gpu=true`), result/log archived to `H:\MAXXENCHESS\sprt\m5\kaggle_lc0_cuda_result.json` (11,791 B, SHA-256 `c98d1aa4f05e2d2cb3d433cb3faa99058ff0dbfa13a9a4ade1df1ff363567a28`) and `kaggle_lc0_cuda.log` (15,554 B, SHA-256 `20c6cf63d00c18ecae7f26099898b239f78467d726ba82d155f9d4dc28b6879e`; manifests `sprt-m5-kaggle-lc0-cuda-result`, `sprt-m5-kaggle-lc0-cuda-log` verified OK).
- **Pinned provenance:** Lc0 commit `fbe586b620f4658bbfafb65fc707fb15320125ff` (`checked_out` matched); ONNX Runtime GPU CUDA13 `v1.32.0` (`onnxruntime-linux-x64-gpu_cuda13-1.32.0.tgz`, SHA-256 `f7f4bdaa2db5edd0652e9c205f2cba18317f74af3bf2fdeefa34b5af160f10f0` in BT4 label run); Meson flags `-Dbuildtype=release -Dcutlass=false -Dcudnn=false -Dispc=false -Dopenblas=false -Dblas=false -Dplain_cuda=true -Donnx=true`.
- **Build:** `build_ok=true`, Lc0 binary `/tmp/maxxen_kaggle/lc0/build/release/lc0` (13,157,112 B; full `ninja` ~370 s; engine-only `ninja lc0` 273.7–276.0 s).
- **BT4 net:** `BT4-1024x15x32h-swa-6147500-policytune-332.pb.gz`, 382,645,315 B, SHA-256 `e6ada9d6c4a769bfab3aa0848d82caeb809aa45f83e6c605fc58a31d21bdd618`, gzip CRC OK.
- **Probes:**
  - `onnx-cuda` (fp32): `ok=true`, `uciok/readyok/time=true`, first `go movetime 1500` takes ~7.5–7.9 s including ~6 s cold ORT/CUDA init; 430–477 nodes @1.3 s, 465–504 nps, `bestmove d2d4`.
  - `cuda-fp16`: `ok=true`, `go_sec=4.51`, 967 nodes @1.3 s, 751 nps, depth 5 vs 4; matches `config/baselines.lock` `sprt_backend=cuda-fp16`.
- **SF19 Linux + NNUE:** Stockfish 19 tarball SHA-256 `9defc0d4e55d49c65a6d042f3e571a39fcea499ade6dbe741b53b8c65e03611f`, NNUE `nn-1a298aa575a0.nnue` SHA-256 `1a298aa575a085434d29027978dc36867fe9c5bcea9376654b7a8eba1e52dfc2` (verified on Linux smoke, CUDA test, GPU SPRT, and BT4 label kernels).

---

## 4. BT4 CUDA Labeling Shards & Shallow-Depth Caveat

- **Kernel:** `frmaxxen/maxxen-bt4-label` v2 COMPLETE (`2026-12-28T21:39:22Z`; ~24.7 min queue + 21.4 min run; v1 errored 0.2 s into labeling due to a wrapper passing `--worker-timeout` unsupported by the patched-from-HEAD clone; v1 log retained in `stage/colab_cuda_m5/kaggle_bt4_label_v1_argbug/`).
- **Settings:** `--lc0-args=--backend=onnx-cuda --lc0-threads 2 --lc0-minibatch 16 --lc0-multipv 3 --lc0-movetime-ms 300 --workers 2`, `--sf-threads 1 --sf-hash 128`, no Syzygy on Kaggle. Input shards uploaded to `frmaxxen/maxxen-assets` (Kaggle auto-decompressed `.jsonl.gz` → `.jsonl`; uncompressed SHA-256 verified inside kernel: m4run01 `e00a9aab...`, seed1000 `2cf449dc...`).
- **Preflight:** `onnx-cuda` BT4 ok (`go_sec 7.78`, 353 nodes / 438 nps, `bestmove d2d4`).

| Shard | Records (tr/va/te) | Lc0 fields (both / Lc0-only) | Visits min/p25/med/p75/p90/p99/max | Depth histogram (1/2/3/4) | Runtime | Bytes & SHA-256 |
|---|---:|---:|---|---|---:|---|
| `oracle_q_m4run01_3000_bt4.jsonl.gz` | 2,988 (2269/224/495) | 8,831 (6,987 / 1,844) | 1 / 2 / 3 / 5 / 12 / 35 / 3,317 (mean 6.05) | 5913 / 2618 / 273 / 27 (depth>1 33.0%) | 625.2 s | 991,915 B · `a741a7ee0fb0f495f1b96dd061056472aec3b5228dc84ef3bd1a7b62b1890e68` |
| `oracle_q_seed1000_bt4.jsonl.gz` | 998 (739/167/92) | 2,956 (2,416 / 540) | 1 / 2 / 3 / 6 / 16 / 31 / 67 (mean 5.60) | 1786 / 1046 / 118 / 6 (depth>1 39.6%) | 312.0 s | 343,773 B · `a795bc65bac2b5dbeeccb0fa0a625e58a6611c3fa5dc70bef1feebfbac78ec40` |

- Schema validation: both `validate_oracle_record.py` `OK records=2988/998 schema=oracle_candidate_v1 VERDICT: PASS`; splits/position_ids identical to SF inputs, 0 cross-split leakage. Syzygy-tagged records preserved from input: 139 (m4run01), 66 (seed1000); new Lc0-only candidates in ≤5-piece endgames were SF19-probed at record `probe_depth` (16 / 18) instead of Syzygy.
- Archived H: `labeled/oracle_q/oracle_q_m4run01_3000_bt4.jsonl.gz` (manifest `labeled-oracle-q-m5-m4run01-3000-bt4`), `labeled/oracle_q/oracle_q_seed1000_bt4.jsonl.gz` (`labeled-oracle-q-m5-seed1000-bt4`), `sprt/m5/maxxen_bt4_label_result.json` (`sprt-m5-maxxen-bt4-label-result`), `sprt/m5/maxxen_bt4_label.log` (`sprt-m5-maxxen-bt4-label-log`) — all verified OK.
- **Shallow-depth honesty caveat:** BT4 is ~3–5× deeper than local T1 v2 (T1 median 1 visit, depth>1 9/8831 = 0.10% m4run01 and 8/2956 = 0.27% seed1000; BT4 median 3 visits, depth>1 33–40%, p90 12–16), using the real BT4 network, but remains shallow (median depth 1–2) because 300 ms/move with two concurrent `onnx-cuda` fp32 contexts on one T4 yields low per-process node counts. One endgame record reached 3,317 visits via transpositions; p99 is 31–35. Deeper single-context/fp16 labeling is a clear next step.

---

## 5. Ranker Flywheel, Tuning, Calibration & BT4 Experiments

### A. Datasets

| Dataset | Records (train/val/test) | SF / Lc0 features | Notes |
|---|---:|---|---|
| `oracle_q_seed1000_v2` (T1) | 998 (739/167/92) | SF14/p18 + T1 `onnx-cpu` (2,956 Lc0 fields, 615 Lc0-only) | M4 training set; H: `labeled-oracle-q-m4-seed-1000` |
| `oracle_q_m4run01_3000_v2` (T1) | 2,988 (2269/224/495) | SF12/p16 + T1 `onnx-cpu` (8,831 Lc0 fields, 1,884 Lc0-only, 139 syz) | H: `labeled-oracle-q-m5-m4run01-3000` (`57636b2d...`) |
| Combined T1 | 3,986 (3008/391/587) | 11,787 Lc0 fields | Zero overlap between seed1000 and m4run01 |
| Combined BT4 | 3,986 (3008/391/587) | 11,787 Lc0 fields (2,384 Lc0-only) | Shallow BT4 (Section 4); zero overlap |

### B. Experiments & Decisions (val-only selection; test reported separately)

| Experiment / Model | Data | Key Result (default `w=0.25, thr=0.25` unless noted) | Decision |
|---|---|---|---|
| M4 deployed (`4c5e99a1...`) | seed1000 T1 | Combined val 0.001060 / test 0.003380 (pure 0.003733); new3000 test 0.003092 (pure 0.003432); seed1000 test 0.004929 | **HOLD** (reference) |
| Flywheel Round 1: `m5_m4cfg`, `m5_sweep` (`h=48, wd=0.005, mse=0`) | Combined T1 | `m5_sweep` pure test improves (comb 0.003561, new3000 0.003228) but blended regresses (0.004043 / 0.003878) due to uncalibrated raw logit scale/offset | Do not promote |
| Fusion grid tuning (`tune_fusion.py`, 81 cells) | T1 datasets | Current defaults `(0.25, 0.25)` val-optimal on all 3 datasets; no config change supported | Keep `config/maxxen.toml` unchanged |
| Sweep blend analysis (`m5_sweep_blend_analysis.json`) | Combined + new3000 T1 | Strict val_best `(0.25,0.25)` fails; higher `w=0.35/0.40` tied plateau beats M4 on tests but CI includes 0; pure regresses vs SF on val; mixture oracle gains tiny | Keep M4/defaults |
| Calibrated candidate: `m5_cal_best.ranker` (`m5_cal_r2_mse05_wd005_h24_cal`, SHA `ed7c9da7...`, 17,559 B) | Combined T1 train 3,008; val affine `a=1.82, b=-1.1` folded into `W2/b2` | Comb val pure 0.001714 / blend 0.001060; comb test pure 0.003732 / blend 0.003298 (−0.000082 vs M4, 2 improved / 0 worsened, CI upper 0.000000); new3000 test 0.003430 / 0.002995 (−0.000097); C++ parity PASS `4.987e-12` | Formally meets threshold but 2-record margin on shallow T1 → **HOLD in favor of M4**; archived |
| T1→BT4 shift (M4/cal_best on BT4 features) | Combined BT4 | M4 comb test blend 0.004585 / pure 0.004026; `m5_cal_best` 0.004608 / 0.004009 — both lose to SF top1 (0.003750) | Confirms feature-domain shift |
| BT4 retrain: `m5_bt4_comb_h48_cal.ranker` (SHA `6eb075bd...`, 34,901 B) | Combined BT4 train 3,008; affine `a=1.22, b=-0.65` | BT4 comb val 0.001189 / 0.001932; BT4 n3000 test blend 0.004354 / pure 0.003377; BT4 comb test blend 0.004299 / pure 0.003616; beats M4 on BT4 and beats SF pure, but **blended still > SF top1** (0.003750/0.003452) and regresses on T1 comb test (0.003566 vs 0.003380); parity PASS `4.998e-12` | **HOLD M4**; archived as BT4-specialized candidate |
| BT4 blend grid (`m5_bt4_blend_analysis.json`, 81 cells) | BT4 + T1 shards | **Q1 NO**: 0/81 (0/4 val-tied) cells make BT4 model blended beat SF top1 on both BT4 tests; **Q2 NO**: backend-dependent model/config required (T1 regresses); **Q3 NO**: higher `w` worsens BT4 val (`w=0.30` val 0.001478 vs 0.001189 at 0.25; `w=0.50` comb test 0.003917 > SF 0.003750) | Keep M4/defaults; BT4-specific model/config needed for BT4 regime |

- Honest caveats: small held-out tests (seed1000 n=92, m4run01 n=495, combined n=587); heterogeneous SF depth (SF14/p18 vs SF12/p16); local T1 features are shallow and BT4 features are also shallow at 300 ms; offline oracle regret is a proxy, not an SPRT/strength claim.

---

## 6. SPRT Suite Results

| Run / Environment | Matchup & Config | Games / rc | Engine A W/D/L (score) | SPRT LLR (bounds ±2.944) | Decision |
|---|---|---:|---|---|---|
| Linux smoke v7 (Kaggle CPU) | `sf_baseline`: MaxxenSF (`stockfish_only`) vs SF19; 2T/128MB, tc 2+0.02, uho_200 | 2/2, rc=0 (14.26 s) | 0/1/1 (0.25) | `-0.0578` | Functional PASS (`success=true`); inconclusive |
| Local ablation (Win CPU, T1 onnx-cpu) | `ablation_ranker`: MaxxenRanker vs MaxxenNoRanker hybrid; SF19 2T/128MB + Lc0 T1 2T/mb1/mpv3, st=0.5, uho_200 | 4/4, rc=0 (250.66 s) | 1/2/1 (0.50) | `-0.00418` | Functional PASS; ranker_used 145/214 vs 0/215, syz 14/14, logs 429 rows PASS |
| Kaggle CPU v2 `m5_sf_baseline_4g` | `sf_baseline`: MaxxenSF (`stockfish_only`) vs SF19; 2T/128MB, st=1.0, uho_200 | 4/4, rc=0 (12m59s) | 0/2/2 (0.25) | `-0.133` | Functional PASS; inconclusive |
| Kaggle CPU v3 `m5_maxxen_vs_sf_stockfish_only` | `maxxen_vs_sf` (`stockfish_only`, Lc0 disabled) vs SF19; 2T/128MB, st=1.0, uho_200 | 4/4, rc=0 (14m07s) | 0/2/2 (0.25) | `-0.133` | Functional PASS; inconclusive |
| Kaggle GPU v2 `m5_gpu_maxxen_vs_lc0_2g` | `maxxen_vs_lc0`: Maxxen hybrid (SF19 2T/128MB MultiPV=5 + internal Lc0 BT4 `onnx-cuda` + ranker w=0.25) vs Lc0CUDA (pinned `fbe586b6` `onnx-cuda` + BT4); st=1.0, timemargin=20 s, uho_200, concurrency 1 | 2/2, rc=0 (218.8 s match; 16m23s kernel) | 1/1/0 (0.75) | `+0.0524` | **Functional GPU PASS** (inconclusive; no strength claim); logs 134 recs `candidate_record_v1` PASS, ranker_used 107/134 (79.9%), syz 0, disagreements 92; Lc0 visits med 455 / p90 799 / depth med 7 |
| Kaggle GPU v3 `m5_gpu_v3_maxxen_vs_lc0_6g` | `maxxen_vs_lc0`: Maxxen hybrid (SF19 2T/128MB MPV5 + internal Lc0 BT4 `cuda-fp16` 2T/MPV3/MinibatchSize=1 + ranker 0.25) vs Lc0CUDA (`fbe586b6` `cuda-fp16` BT4 2T/MinibatchSize=16); st=1.0, uho_200, concurrency 1 | 6/6, rc=0 (903.27 s) | 2/3/1 (0.5833) | `+0.0492` | **Functional GPU PASS** (inconclusive; no strength claim); logs 589 recs `candidate_record_v1` PASS, ranker_used 469/589 (79.6%), syz 0, disagreements 430 |
| Kaggle GPU v3 `m5_gpu_v3_maxxen_vs_sf_hybrid_4g` | `maxxen_vs_sf` hybrid: Maxxen (SF19 2T/128MB MPV5 + internal Lc0 BT4 `cuda-fp16` 2T/MPV3/MinibatchSize=1 + ranker 0.25) vs Stockfish19 (2T/128MB default MPV1); st=1.0, uho_200, concurrency 1 | 4/4, rc=0 (585.93 s) | 0/2/2 (0.25) | `-0.133` | **Functional GPU PASS** (inconclusive; no strength claim); logs 295 recs `candidate_record_v1` PASS, ranker_used 195/295 (66.1%), syz 0, disagreements 236 |

- **Notes & caveats:** Kaggle CPU v1 attempt timed out cleanly at 840 s after 4 completed games before report generation (fixed with process-group kill + 4-game st=1 strategy). Linux smoke v7 ran at repo commit `d65f1ff` (ancestor of HEAD `3ee3585`; diff touches only `kaggle/lc0_cuda_test/` and `notebooks/colab_lc0_cuda.ipynb`). Local Windows ablation and Kaggle GPU v2/v3 all produced LLRs inside `[-2.944, +2.944]`; **no parent-beating strength claim is made**. GPU v2 used `onnx-cuda` (fp32) and temporarily raised `search_grace_ms=25000` / `ready_timeout_ms=240000` in a temp config only (repo config untouched) to absorb ~7.5 s cold CUDA/ORT init; it also exposed the `MiniBatchSize` casing bug (Section 7).
- **GPU H: archives for v2 (7 manifests verified OK):** `m5_gpu_sprt_maxxen_vs_lc0_v1_result.json` (`4d8f775c...`), `..._kaggle_logs.txt` (`dd145ba7...`), `m5_gpu_maxxen_vs_lc0_2g.pgn` (`b102e68c...`), `..._report.json` (`33a832c3...`), `..._cutechess.log` (`a340ee57...`), `..._hybrid_1695.jsonl.gz` (134 rows, `d71aac62...`), `m5_gpu_maxxen_vs_lc0_2g_summary.json` (`701dcec8...`).

### Kaggle GPU SPRT v3 (`frmaxxen/maxxen-gpu-sprt` v3, `cuda-fp16` + `MinibatchSize` fix)

- **Kernel / run:** `stage/m5_sprt/gpu_kernel_maxxen_vs_lc0_v3` (`frmaxxen/maxxen-gpu-sprt` v3), COMPLETE in **32m35s** (`2026-12-28T22:19:15Z`–`22:50:11Z`; compute ~1,856 s; cmake 1.36 s, MAXXEN build 30.61 s, Lc0 setup 6.08 s, `ninja lc0` 278.82 s).
- **Probes (same T4 run):** `cuda-fp16` ok (`go_sec 4.67`, **1,045 nodes / 813 nps** @1,298 ms, depth 5, `bestmove d2d4`) vs `onnx-cuda` ok (`go_sec 7.85`, 479 nodes / 489 nps @1,300 ms, depth 4).
- **Option verification:** runtime `MiniBatchSize`→`MinibatchSize` patch applied ONLY to the ephemeral Kaggle clone (GitHub main `3ee3585` predates the working-tree fix in Section 7; before/after SHAs recorded; local repo/config untouched). Hybrid preflight internal Lc0 `--logfile` confirmed `>> setoption name MinibatchSize value 1`; opponent CuteChess logged `Lc0CUDA(1): setoption name MinibatchSize value 16` with **0 `MiniBatchSize` warnings**; generated config has `minibatch_size = 1`, `threads = 2`, `multipv = 3`, `args = ["--backend=cuda-fp16", "--weights=BT4"]`.
- **Job (a) `m5_gpu_v3_maxxen_vs_lc0_6g`:** 6/6 games, rc=0, 903.27 s; **2W/3D/1L** (score 0.5833); Elo +58.45, 95% CI `[-162.21, +353.66]` (CuteChess `58.5 ± 226.1`, LOS 71.8%); **SPRT LLR `0.0492` (+1.7%)** inside `±2.944` → inconclusive functional PASS (no strength claim). Games: G1 `1-0` 217 ply, G2 `1/2-1/2` 115 ply, G3 `1/2-1/2` 226 ply, G4 `1/2-1/2` 289 ply, G5 `1-0` 110 ply, G6 `0-1` 222 ply; no forfeits/crashes/illegal moves. Logs: 589 records (`candidate_record_v1` PASS), `ranker_used 469/589` (79.6%), `syzygy_used 0`, disagreements 430 (consensus 398 / fusion-level2 191), 1,748 Lc0 candidates (visits min/med/p90/max `2/266/722/52,599`, depth min/med/max `1/7/20`), opponent Lc0CUDA nps med 1,164 / p90 10,170.
- **Job (b) `m5_gpu_v3_maxxen_vs_sf_hybrid_4g`:** 4/4 games, rc=0, 585.93 s; **0W/2D/2L** (score 0.25); Elo -190.85, 95% CI `[-3600, +22.9]` (CuteChess `-190.8 ± 451.9`, LOS 7.9%); **SPRT LLR `-0.133` (-4.5%)** inside `±2.944` → inconclusive functional PASS. Games: G1 `1/2-1/2` 130 ply, G2 `0-1` 121 ply, G3 `1/2-1/2` 219 ply, G4 `0-1` 121 ply (Maxxen drew both White games, lost both Black games); no forfeits/crashes/illegal moves. Logs: 295 records (`candidate_record_v1` PASS), `ranker_used 195/295` (66.1%), `syzygy_used 0`, disagreements 236, 859 Lc0 candidates (visits `1/269/439/80,680`, depth med 6 / max 20).
- **Caveats:** capped 6+4 games, UHO-200 openings 1–3 / 1–2 both colors, st=1 s/move, no Syzygy on Kaggle (`syzygy_used=0`); LLRs far from `±2.944` (no strength/parent-beating claim). With the fix honored, internal Maxxen Lc0 uses deployed `minibatch_size=1` (likely suboptimal on GPU — **M6 config consideration:** set higher/auto GPU minibatch, e.g., 16, while opponent used 16); internal SF19 uses MultiPV=5 vs standalone SF19 MultiPV=1; cold-start ~4.1 s absorbed via `timemargin=20000` + temp base-config `search_grace_ms=25000` only.
- **H: v3 archive (11 new manifests verified OK; `GPU_V3_TOTAL=11 FAILURES=0`):** `m5_gpu_sprt_v3_cuda_fp16_result.json` (35,096 B, `56157a27...`), `_kaggle_logs.txt` (7,232 B, `8f9835f7...`), `_summary.json` (10,526 B, `d9367784...`), `m5_gpu_v3_maxxen_vs_lc0_6g.pgn` (23,316 B, `43a00db8...`), `_report.json` (`cae78b05...`), `_cutechess.log` (`6ec8e48d...`), `_hybrid_1696.jsonl.gz` (229,385 B, `ab24157b...`, 589 rows), `m5_gpu_v3_maxxen_vs_sf_hybrid_4g.pgn` (11,808 B, `a00e11ae...`), `_report.json` (`da1d01ee...`), `_cutechess.log` (`9245776b...`), `_hybrid_14097.jsonl.gz` (112,340 B, `4a4ccff2...`, 295 rows); manifests `sprt-m5-gpu-v3-cuda-fp16-*` verified OK.

---

## 7. `MiniBatchSize` → `MinibatchSize` UCI Option Bug Fix

- **Discovery:** GPU SPRT v2 CuteChess log warned `Warning: Lc0CUDA doesn't have option MiniBatchSize`. Direct Lc0 `uci` output confirms the option is case-sensitive `MinibatchSize` (`onnx-dml/lc0.exe` and `cpu-dnnl/lc0.exe`: `option name MinibatchSize type spin default 0 min 0 max 1024`).
- **Root cause:** `src/uci_engine.cpp:300` used `setOptionIfSupported("MiniBatchSize", ...)` (which silently returned false because `options_` holds `MinibatchSize`), and `scripts/run_sprt.py:281` passed `option.MiniBatchSize=...` to CuteChess. Both Lc0 processes silently kept Lc0 default MinibatchSize.
- **Fix (working tree, uncommitted per instruction):**
  - `src/uci_engine.cpp:300`: `MiniBatchSize` → `MinibatchSize`
  - `scripts/run_sprt.py:281`: `option.MiniBatchSize=` → `option.MinibatchSize=`
  - `scripts/label_lc0.py:59` and `kaggle/lc0_cuda_test/lc0_cuda_build_test.py:147` were already correct.
  - Only remaining old-spelling text: historical prose in `docs/M1_REPORT.md:15` (intentionally untouched). Internal `minibatch_size` config keys and `--lc0-minibatch` CLI args unchanged.
- **Verification (documented in `stage/colab_cuda_m5/minibatch_fix_verification.json`):**
  - Rebuilt `build/maxxen-1.0.0.exe` (2026-12-29 03:46:39 local); `build/maxxen_fusion_tests.exe` PASS (`FUSION_UNIT_TESTS_PASS`, `RANKER_UNIT_TESTS_PASS latency_ms=0.00219445 version=2` [verifier #70: `0.0021906`], `SYZYGY_UNIT_TESTS_PASS`).
  - Local CuteChess debug smoke (`bench/results/m5_minibatch_fix_smoke`, `maxxen_vs_lc0`, 2 games, st=0.2, `dev_16.epd`, T1 `onnx-cpu`, `--lc0-minibatch 16`): rc=0, 2/2 games, 20.18 s, 2W/0D/0L, **0 warnings**; CuteChess log L85 `>Lc0CUDA(1): setoption name MinibatchSize value 16`; hybrid ranker/syzygy loaded and disagreements logged.
  - Direct internal Lc0 log check (`--logfile`): Maxxen sends `>> setoption name MinibatchSize value 16` (alongside Threads 2, MultiPV 3, UCI_ShowWDL true, ScoreType centipawn); no wrong spelling.
  - Independent verifier verification (#64): PASS.

---

## 8. Verification & Regression Evidence

- **Independent verifier PASS records (read-only checks):**
  - Baseline M4/M5-prep manifests 11/11 OK; deployed model `4c5e99a1...` matches `baselines.lock`.
  - M5 ranker flywheel 13 manifests OK + C++ parity PASS (`m5_m4cfg` `4.995e-12`, `m5_sweep` `4.989e-12`).
  - Tuning reports & analyses: `ranker-m5-tuning-report` PASS; `ranker-m5-sweep-blend-analysis` PASS; `ranker-m5-bt4-blend-analysis` PASS (#69).
  - Calibration candidates 15 manifests OK; `m5_cal_best` parity `4.987e-12` PASS; metrics reproduced.
  - BT4 shards + result/log (4 manifests) PASS (#50); schema/split/leakage + BT4-vs-T1 depth checks reproduced; cross-platform script edits reviewed + local smokes PASS.
  - BT4 retrain 4 manifests OK; `bt4_comb_h48_cal` parity `4.998e-12` PASS; metrics reproduced.
  - `MiniBatchSize`→`MinibatchSize` fix PASS (#64).
  - Linux smoke + SPRT 15 CPU/local + 7 GPU v2 + 11 GPU v3 manifests OK (39 `sprt-m5-*` manifests total verified OK; #40/#59/#76).
- **Full Windows regression suite on `MinibatchSize`-fixed build (verifier #70 — ALL PASS):**
  - `build/maxxen_fusion_tests.exe`: exit 0 (`FUSION_UNIT_TESTS_PASS`, `RANKER_UNIT_TESTS_PASS latency_ms=0.0021906 version=2`, `SYZYGY_UNIT_TESTS_PASS`).
  - `scripts/run_sprt.py` minibatch check: generated hybrid config preserves `minibatch_size = 1` and `mode = "hybrid"`; command contains `option.MinibatchSize=` and no `option.MiniBatchSize=`.
  - `tests/test_m1_uci.py`: exit 0, `VERDICT: PASS` (7/7 tests: handshake 0.51 s, SF depth 8 `e2e4`, stop infinite, PrimaryEngine swap, crash recovery, config swap, CuteChess 2-game 10.6 s `['0-1','1-0']`).
  - `tests/test_m2_fusion.py`: exit 0, `VERDICT: PASS` (4/4 tests: hybrid `ranker=1 w_rank=0.25`, tactical `ranker=0 syz=1`, schema OK 3 records, SF19 SPRT smoke 14.1 s `['1-0','1-0']`, staged+verified `m2-hybrid-sample.json` & `m2-sf-only-sprt.json`).
  - `tests/test_m4_end_to_end.py --skip-match`: exit 0, `VERDICT: PASS` (unit + live hybrid `ranker=1 w_rank=0.35` + fallback `threshold=0.99 → ranker=0` + live Syzygy `d1d6` `wdl_mover=+2` `syz=1`; parity 80 recs/443 cands `max_abs_diff=4.985e-12`; held-out eval PASS).
  - Post-test hashes confirmed unchanged: `models/maxxen1.0.0.ranker` `4c5e99a1...`, `config/baselines.lock` `a21994cf...`.

---

## 9. H: Data Lake Manifest Inventory & Verification Counts

- **Total manifests on `H:\MAXXENCHESS\manifests\` (final, after GPU SPRT v3): 110** — by tier: `models` 40, `sprt` 43, `raw` 16, `labeled` 3, `oracle_q` 3, `schemas` 3, `disagreements` 2.
- **M5 manifests: 76** = 34 `ranker-m5-*` (models/checkpoints) + 3 `labeled-oracle-q-m5-*` (oracle_q) + 39 `sprt-m5-*` (sprt).
  - `ranker-m5-*`: **34/34 verified OK** — flywheel 12 + cal 15 + BT4 retrain 4 + tuning/blend analysis 3 (`tuning-report`, `sweep-blend-analysis`, `bt4-blend-analysis`). (Plus 1 oracle_q `labeled-oracle-q-m5-m4run01-3000` verified in the flywheel batch.)
  - `labeled-oracle-q-m5-*`: **3/3 verified OK** — `labeled-oracle-q-m5-m4run01-3000` (T1 2,988), `labeled-oracle-q-m5-m4run01-3000-bt4` (BT4 2,988), `labeled-oracle-q-m5-seed1000-bt4` (BT4 998).
  - `sprt-m5-*`: **39/39 verified OK** — linux-smoke 2, linux-sprt CPU/local 15 (ablation 5, sf_baseline v2 5, maxxen_vs_sf v1 5), linux-sprt GPU v2 7, linux-sprt GPU v3 11 (`sprt-m5-gpu-v3-cuda-fp16-*`), colab-cuda/Kaggle CUDA+BT4 4 (`sprt-m5-kaggle-lc0-cuda-{result,log}`, `sprt-m5-maxxen-bt4-label-{result,log}`).
- Baseline/M4 manifests (9 verified) + M5 Linux smoke (2 verified, counted in `sprt-m5-*`): 9 M4/baseline = `labeled-oracle-q-m4-seed-1000`, `ranker-m4-v2-{sf14-lc0t1,eval,report-full,sweep}`, `baseline-lock-m4`, `sprt-m4-hybrid-match{,-report}`, `m4-hybrid-match-logs`; 2 M5 = `sprt-m5-linux-smoke-{result,log}`.

---

## 10. Honest Gaps & Next Steps (M6)

1. **Deeper BT4 labels:** Current BT4 labeling is shallow (300 ms/move, 2 concurrent `onnx-cuda` fp32 contexts on T4 → median 3 visits, depth 1–2). Re-run with `cuda-fp16` (751 nps probe), a single Lc0 worker/context (or time-sliced sequential queries), longer movetime (1,000–2,000 ms, target hundreds of nodes/pos), and consider Syzygy support for ≤5-piece endgames; re-evaluate ranker on deeper BT4 features.
2. **Longer, fairer GPU SPRT & GPU minibatch config:** Run 10–20+ game matches with `cuda-fp16` + fixed `MinibatchSize=16`, set a GPU-appropriate `engines.lc0.minibatch_size` (current deployed `1` is honored now but suboptimal on T4; 16 or backend auto recommended), document internal vs opponent hardware/resources (SF threads/hash/MultiPV, Lc0 threads/minibatch/movetime/nodes), and add a capped-resource sanity SPRT. No parent-beating claim until SPRT LLR crosses `±2.944`.
3. **Dataset breadth & hygiene:** Unify SF depth across shards (seed1000 SF14/p18 vs m4run01 SF12/p16); increase held-out test sizes beyond n=92/495/587; keep strict val-only selection and zero T1 test leakage when training on T1+BT4.
4. **Pre-M6 freeze:** Commit reviewed fixes (`MiniBatchSize`→`MinibatchSize`, cross-platform `oracle_label.py`/`label_lc0.py`); review/clean untracked Colab bridge scripts and staging files; ensure no secrets/binaries tracked; re-run full regression suite (`test_m1_uci.py`, `test_m2_fusion.py`, `test_m4_end_to_end.py --skip-match`, `maxxen_fusion_tests.exe`) and confirm `baselines.lock` / deployed `maxxen1.0.0.ranker` are unchanged.
5. **M6 release deliverables (per plan):** Freeze binary/model/`baselines.lock`/manifests, GitHub CI green, tag `v1.0.0`, release assets + Arena/CuteChess setup and independent-upgrade guide; optional Colab T4 path remains available if user switches runtime from CPU to GPU.
