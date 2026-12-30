# MAXXEN 1.0.0

[![CI](https://github.com/xmanya26911-bit/maxxenchess/actions/workflows/ci.yml/badge.svg)](https://github.com/xmanya26911-bit/maxxenchess/actions/workflows/ci.yml)
[![Stockfish Auto-Update](https://github.com/xmanya26911-bit/maxxenchess/actions/workflows/stockfish-auto-update.yml/badge.svg)](https://github.com/xmanya26911-bit/maxxenchess/actions/workflows/stockfish-auto-update.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
![C++20](https://img.shields.io/badge/C%2B%2B-20-00599C?logo=c%2B%2B&logoColor=white)
![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![Stockfish](https://img.shields.io/badge/base-Stockfish%20latest%20dev-orange)
![Triumviratus 9.0](https://img.shields.io/badge/optional-Triumviratus%209.0-8A2BE2)
[![Tag](https://img.shields.io/badge/tag-v1.0.1-blue)](https://github.com/xmanya26911-bit/maxxenchess/releases/tag/v1.0.1)

**MAXXEN 1.0.0** is a C++20 hybrid chess engine system and single UCI engine (`maxxen-1.0.0`) that supervises independently updateable external engines, merges their MultiPV candidates through a phase-aware fusion layer with 5-piece Syzygy tablebase support, logs structured `CandidateRecord v1` JSONL telemetry, and optionally applies the trained `MaxxenRanker` candidate-ranking MLP.

The recommended default profile (**Option B**, [`config/maxxen_auto.toml`](config/maxxen_auto.toml)) runs **Stockfish latest only** through the SF-only hybrid path with an automatic thread-budget policy — no GPU, Lc0, or ranker download required. Optional profiles preserve the M6 GPU/CUDA deep-BT4 hybrid (`Stockfish 19 + Lc0 + deep ranker`), the M7 SF-only release profile, and the M8 three-engine **Triumvirate** fusion mode (`Stockfish dev + Triumviratus 9.0`).

**Latest release:** [`v1.0.1`](https://github.com/xmanya26911-bit/maxxenchess/releases/tag/v1.0.1) — source release containing the M7 SF-only profile, M8 Triumviratus/Option B, monthly Stockfish auto-update, CI/governance polish, and the master knowledge base. Historical tag [`v1.0.0`](https://github.com/xmanya26911-bit/maxxenchess/releases/tag/v1.0.0) remains at M6 (`f05f845`).

> **Honest scope up front:** MAXXEN makes **no “world's best” claim**. Its one verified SPRT bound crossing compares a **newer official Stockfish dev build** wrapped in SF-only MAXXEN against older **Stockfish 19** on an equal-resource 1 s/move profile. Against the same latest Stockfish version at equal resources, wrapper controls are ~50%. See [Verified Results & Honest Caveats](#verified-results--honest-caveats).

## Highlights

- **All three levels ship in 1.0.0** (no artificial 2.0.0 dependency):
  - **Level 1 — Supervisor:** C++20 process supervisor + UCI bridge (`CreateProcessW` / POSIX `fork`+`execvp`), parallel hybrid search, crash/hang recovery, config- and UCI-driven engine swapping without recompilation.
  - **Level 2 — Fusion layer:** MultiPV candidate merge, eval normalization, phase routing, disagreement detection, deterministic tie-break, 5-piece Syzygy (Fathom) root/non-root probing, `CandidateRecord v1` JSONL logger.
  - **Level 3 — `MaxxenRanker`:** compact 49-feature MLP (`MAXXENRANKER 2`, hidden 24/48, ~2.4 µs/position) with confidence fallback and tactical safety gates; weights swap without recompiling.
- **Option B automatic profile:** budget `< 8` → Stockfish dev `min(4, budget)` threads, MultiPV 1; budget `>= 8` → 8 threads, MultiPV 1; Triumviratus/Lc0/ranker always off (`fusion.mode="hybrid"`).
- **Transparent & deterministic:** `info string maxxen ...` telemetry, additive JSONL schema, Python↔C++ fusion parity ~5e-7 across 5,063 logged decisions (smoke 173, offline 136, local 2,035, Kaggle 2,719).
- **Evidence-first engineering:** SHA-256-verified baselines ([`config/baselines.lock`](config/baselines.lock)) and data lake (1,121 manifests on `H:\MAXXENCHESS` as of 2026-12-30), verifier-audited M0–M8 reports, reproducible CuteChess SPRT tooling.
- **Always current:** GitHub Actions CI, monthly Stockfish release auto-update (≈ every 30 days), Dependabot, governance and security policies.

## Architecture

```mermaid
flowchart TD
    GUI["Arena / CuteChess via UCI"] --> FRONT["maxxen-1.0.0 UCI Frontend"]
    FRONT --> CFG["Config loader + Option B auto thread profile"]
    CFG --> SUP["Level 1: Engine Supervisor"]
    SUP --> SF["Stockfish child process"]
    SUP --> LC0["Lc0 child process (optional)"]
    SUP --> TRI["Triumviratus 9.0 child process (optional)"]
    SF --> CAND["Candidate Collector + Eval Normalizer"]
    LC0 --> CAND
    TRI --> CAND
    CAND --> RANK["Level 3: MaxxenRanker (optional)"]
    CAND --> FUSE["Level 2: Fusion Arbiter + Gates"]
    RANK --> FUSE
    SYZ["5-piece Syzygy (Fathom)"] --> FUSE
    FUSE --> OUT["UCI bestmove + telemetry"]
    FUSE --> LOG["CandidateRecord v1 JSONL -> D: stage -> H: data lake"]
```

### Fusion modes & formula summary

- **Modes:** `hybrid` (SF + optional Lc0; used by SF-only profiles with Lc0 disabled), `single`, `stockfish_only`, `lc0_only`, and M8 `triumvirate` (SF + Triumviratus + optional Lc0).
- **Expected score:** SF/Tri cp logistic `1/(1+exp(-0.00368208·cp))` with mate 1/0 (optional `use_sf_wdl`/`use_tri_wdl`); Lc0 WDL `wdlWin + 0.5·wdlDraw`.
- **Scoring:** `base = w_sf·sfExp + w_lc0·lc0Exp (+ w_tri·triExp)` with phase weights (opening fullmove ≤ 8, endgame non-pawn material ≤ 13, tactical if mate / margin ≥ 90 cp / forcing top with margin ≥ 40, else middlegame); unavailable engines are zeroed and remaining weights normalized to 1.0.
- **Penalties & gates:** `missing_penalty = 0.08` (optional clamp), `tri_agreement_bonus = 0.01`, SF/Tri tactical floor (+0.35 at drop > 300 cp), mate safety (+0.50), losing-mate (+1.0), optional SF MPV1 trust penalty; 5-piece Syzygy root override resets ranker weight to 0, non-root TB WDL ±0.05.
- **Ranker:** `final = (1 − w_rank_eff)·base + w_rank_eff·sigmoid(logit) − gatePenalty` (default `weight_ranker = 0.25`, `confidence_fallback_threshold = 0.25`); gated off in `triumvirate` unless `tri_ranker_compat = true`.
- Full formulas, edge cases, telemetry strings and JSONL fields: [Master Knowledge Base §5](docs/MAXXEN_1.0.0_KNOWLEDGE_BASE.md#5-architecture--how-it-works).

## Storage Topology

| Location | Role |
|---|---|
| `D:\MAXXENCHESS\` | Local execution environment (source, build, engines, tools, bench, stage) — NTFS, ~785 GB free |
| `H:\MAXXENCHESS\` | MAXXEN Data Lake (6.5 TB quota, FUSE-rclone / HF Storage) — authoritative cold datasets, baselines, models, manifests |
| GitHub | Source code, CI, immutable release management (no bulk binaries/weights/data) |
| Kaggle | Linux CPU SPRT kernels (`enable_gpu=false`) and Tesla T4 GPU labeling/SPRT runs |

## Profiles & Configurations

| Config | Mode | Internal engines | Ranker | Syzygy | Role |
|---|---|---|---|---|---|
| [`config/maxxen_auto.toml`](config/maxxen_auto.toml) | `hybrid` (auto SF-only) | Stockfish dev only; auto budget `<8` → `min(4,budget)`T MPV1, `>=8` → 8T MPV1 | off | 5-piece | **Option B default automatic profile** (Triumviratus/Lc0/ranker never enabled) |
| [`config/maxxen_sf_dev.toml`](config/maxxen_sf_dev.toml) (protected) | `hybrid` (SF-only) | SF dev `dev-20261229-8af363cd` 4T/512 MPV1 MO30 | off | 5-piece (`probe_depth=1`, `50move_rule=1`) | **M7 final SF-only release profile** (352 g SPRT result vs SF19) |
| [`config/maxxen_triumvirate.toml`](config/maxxen_triumvirate.toml) | `triumvirate` | SF dev 2T/512 MPV2 + Triumviratus 9.0 2T/512 MPV2 | off | 5-piece | **M8 optional Triumvirate profile** (pilot provisional negative/neutral) |
| [`config/maxxen_sf.toml`](config/maxxen_sf.toml) (protected) | `hybrid` (SF-only) | SF19 4T/512 MPV3 | deep `ced993d2…` | 5-piece | M7 SF19-only control baseline |
| [`config/maxxen.toml`](config/maxxen.toml) (protected) | `hybrid` | SF19 4T/512 MPV5 + Lc0 `onnx-cpu` T1 2T/MPV3 | M4 `4c5e99a1…` w=0.25 | 5-piece | M4 CPU-T1 default hybrid |
| [`config/maxxen_gpu.toml`](config/maxxen_gpu.toml) (protected) | `hybrid` | SF19 4T/512 MPV5 + Lc0 `cuda-fp16` BT4 2T/MPV3/minibatch 16 | deep `ced993d2…` w=0.25 | 5-piece | M6 GPU/CUDA Profile B (deep-BT4 ranker) |

Protected defaults must stay unchanged without an audit/re-lock: `maxxen.toml` (`A4FEC30B…`), `maxxen_gpu.toml` (`52F9AF1A…`), `maxxen_sf.toml` (`1326E071…`), `maxxen_sf_dev.toml` (`1B622EA6…`), `baselines.lock` (`ACE8C5EE…`), `models/maxxen1.0.0.ranker` (`4C5E99A1…`), `models/maxxen1.0.0.deep_bt4.ranker` (`CED993D2…`). Full SHA-256 table and engine/asset pins: [Knowledge Base §6](docs/MAXXEN_1.0.0_KNOWLEDGE_BASE.md#6-engines-profiles-configs--models-matrix).

## Quick Start

### Build

```powershell
# Windows PowerShell (optional: load portable toolchain staged in tools/)
. .\scripts\env.ps1
cmake -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build --parallel 4
```

```bash
# Linux / macOS
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --parallel 4
```

### Option B — Automatic SF-Latest-Only Profile (recommended)

```powershell
# 1) Download, SHA-256 verify, extract and UCI-check official Stockfish dev into engines/stockfish-dev/
python .\scripts\fetch_stockfish_dev.py
# 2) Build, then run (UCI engine; budget: --thread-budget N > MAXXEN_THREAD_BUDGET > hardware concurrency)
.\build\maxxen-1.0.0.exe --config config\maxxen_auto.toml --thread-budget 4
```

On startup stderr logs `[maxxen] auto_thread_profile budget=4 branch=sf_only sf_threads=4 mpv=1 tri=off mode=hybrid`. Budget `< 8` runs SF `min(4, budget)`T MPV1; budget `>= 8` runs SF 8T MPV1; Triumviratus, Lc0, and ranker are always disabled by this profile. The 8T branch is resource-asymmetric (8T MAXXEN vs typical 4T opponent) and must be disclosed separately.

### M7 SF-Only Release Profile

Runs internal official Stockfish `dev-20261229-8af363cd` (4T/512 MB, MultiPV 1, Move Overhead 30 ms) through MAXXEN's fusion path with Lc0 disabled, ranker off (`w_sf=1.00, w_lc0=0.00`), and 5-piece Syzygy root probing — no GPU required.

```powershell
python .\scripts\fetch_stockfish_dev.py
.\build\maxxen-1.0.0.exe --config config\maxxen_sf_dev.toml
# Optional SF19-only baseline: .\build\maxxen-1.0.0.exe --config config\maxxen_sf.toml
```

### Optional M8 Triumvirate (Stockfish dev + Triumviratus 9.0)

```powershell
python .\scripts\fetch_stockfish_dev.py
python .\scripts\fetch_triumviratus.py          # SHA-256 + UCI verified; Linux variant auto-selected by CPU flags
.\build\maxxen-1.0.0.exe --config config\maxxen_triumvirate.toml
```

- `scripts/fetch_triumviratus.py` verifies official `Tors3/Triumviratus` v9.0 assets (Windows universal `00c46e5d…`; Linux `avx512` `a0266b06…`, `avx2` `5eabe7a5…`, `avx2-nopext` `8619b163…`, `sse41` `f0d12714…`) and refuses to touch Stockfish directories. Binaries embed `nn-lex-hortensia.nnue` (bench 172,532).
- `scripts/run_sprt.py` adds `--matchup maxxen_vs_tri|maxxen_vs_opp`, `--opp-exe/--opp-name/--opp-file`, `--internal-tri-exe`, `--tri-threads`, `--tri-hash`, `--tri-multipv`, `--tri-move-overhead-ms`, `--tri-eval-file`, `--thread-budget N`.
- **Triumviratus is optional and never enabled by Option B auto.** M8 8-game/arm pilot was provisionally negative/neutral for the 2T+2T split; no strength claim over latest Stockfish dev or Triumviratus 9.0. See [M8 Report](docs/M8_REPORT.md).

### Linux notes

- `scripts/fetch_stockfish_dev.py` installs `engines/stockfish-dev/stockfish` after verifying `stockfish-linux-x86-64-universal.tar.gz`; point `engines.stockfish.path` in a host-edited config copy (or `--internal-sf-exe` in `run_sprt.py`) at the Linux binaries.
- The fetch scripts only write under `engines/stockfish-dev/` or `engines/triumviratus/` and never modify the pinned `engines/stockfish-19/` binary.
- Legacy hybrid/GPU profiles (`config/maxxen.toml`, `config/maxxen_gpu.toml`) require a locally installed Lc0 binary + net; they remain the protected M4/M6 baselines.

## Verified Results & Honest Caveats

> Only paired CuteChess SPRT games with verified W/D/L + LLR + disclosed scope are strength evidence. Offline oracle regret and live-decision sweeps are **proxy metrics**. Full tables: [M7 Report](docs/M7_REPORT.md), [M8 Report](docs/M8_REPORT.md), [M6 Report](docs/M6_REPORT.md), [Knowledge Base §7](docs/MAXXEN_1.0.0_KNOWLEDGE_BASE.md#7-verified-results--exact-numbers).

| Result | Type | Games | Outcome | Scope / caveat |
|---|---|---:|---|---|
| **M7 SF-only vs Stockfish 19** | **SPRT — verified crossing** | **352** | **125W/166D/61L (59.09%), Elo +63.88 CI95 [+37.74, +90.76], CuteChess BayesElo LLR +3.3415 ≥ +2.944** | Internal official SF `dev-20261229-8af363cd` (4T/512 MB MPV1 MO30, ranker/Syzygy off) vs SF19 (4T/512 MB MPV1); equal resources; 1 s/move; UHO-200 seed 20261229 slices s0..s172 (176 openings, 0 overlaps); Kaggle 4 vCPU; **different Stockfish versions** |
| v13..v16 wrapper control | SPRT control | 112 / 120 | 52.23% (LLR +0.1970) / 50.83% (LLR +0.0144) | Internal SF19 vs opponent SF19 — calibrated ~50%, no wrapper inflation |
| Local 5-piece Syzygy arm | SPRT — directional only | 160 | 50W/77D/33L (55.31%), +37.05 Elo CI95 [−1.56, +76.60], LLR +0.8238 | CI includes 0; Maxxen-only 5-piece Syzygy (asymmetric); not pooled with Kaggle arm; `syzygy_used` 16.3% |
| M8 Triumvirate 2T+2T pilot | SPRT pilot (provisional, not a crossing) | 8 g/arm | a1 vs SF dev 0/4/4 (LLR −0.3247); a2 vs Tri 9.0 2/2/4 (−0.0849); a3 SF-only 4T vs Tri 3/4/1 (+0.1080); a4 wrapper 2/5/1 (+0.0605) | All \|LLR\| < 2.944; 2T+2T split provisionally negative/neutral; severe White/Black split (combined 24 g White 5/7/0, Black 0/0/12); **no strength claim over latest SF dev or Tri 9.0** |
| M6 GPU SPRT v4 | SPRT — inconclusive | 16 / 8 / 4 | vs Lc0CUDA BT4 6W/8D/2L (+88.74, LLR +0.226); vs SF19 1/5/2 (LLR −0.0795); ranker ablation 1/3/0 (LLR +0.0818) | All \|LLR\| < 2.944; functional PASS only; capped 1 s/move T4 Lc0 ≠ full-strength Leela |
| M6 deep-BT4 ranker | **Offline proxy** (oracle regret) | n=587 / 481 / 1068 | `ced993d2…` 0.002358 blended vs M4 0.003858, SF top-1 0.003759, deep L2 0.003210; round-2 unseen 0.001015 vs SF 0.001146 | Not Elo; regresses T1 CPU (0.004606 vs 0.003380) → promoted as GPU-only Profile B (`maxxen_gpu.toml`) |

**Honest limitations:**

- **No world-#1 claim; no claim of beating latest Stockfish or full-strength Leela at equal resources.** The M7 SPRT crossing applies strictly to the documented profile comparing newer official Stockfish dev against older Stockfish 19; same-version wrapper controls are ~50%, and in SF-latest-only MPV1 mode fusion collapses to Stockfish's top-1 move (plus Syzygy root override when active).
- **M7 SF-only ranker was negative** (no meaningful improvement over SF top-1 + Syzygy; robust |Δ test_all| ≤ 15e-6, CIs span 0) → ranker disabled in SF-only/Triumvirate profiles. Existing Lc0-trained rankers are out-of-distribution without Lc0 features.
- **M8 Triumvirate integration is functionally verified** (0 warnings/forfeits, schema PASS, deterministic parity ~5e-7) but the 8-game/arm pilot shows no strength gain for the 2T+2T split; Option B therefore defaults to SF-latest-only.
- **The auto 8T branch is resource-asymmetric** (8T MAXXEN vs 4T opponent) and must always be disclosed separately from equal-resource 4T results.
- **M4/M5 fusion/ranker tuning kept defaults** (`weight_ranker=0.25`, `confidence_fallback_threshold=0.25`); all M5/M6/M7 GPU SPRT LLRs were inside ±2.944.
- **Data lake count is dynamic:** 1,121 manifests verified on `H:` as of 2026-12-30; GitHub Actions CI and Stockfish Auto-Update badges are live and green on `main`. **Latest release:** tag `v1.0.1` points to the final `main` release commit described on this page (includes M7/M8/Option B/Stockfish auto-update/repo polish); historical tag `v1.0.0` remains at `f05f845` (M6, 2026-12-29). See [Releases](https://github.com/xmanya26911-bit/maxxenchess/releases/tag/v1.0.1) and [CHANGELOG.md](CHANGELOG.md).

## Automatic Stockfish Updates (GitHub Actions)

MAXXEN tracks new official Stockfish releases automatically — no manual pin edits needed:

- **Workflow:** [`.github/workflows/stockfish-auto-update.yml`](.github/workflows/stockfish-auto-update.yml) runs **every 30 days (monthly, 1st at 06:23 UTC; `cron: "23 6 1 * *"` — cron cannot express an exact 30-day interval)**, on manual **Actions → Stockfish Auto-Update → Run workflow** (optional `dry_run` checkbox), and on pushes touching the updater/fetch script/tests.
- **What it does:** [`scripts/update_stockfish_dev.py`](scripts/update_stockfish_dev.py) queries the official `official-stockfish/Stockfish` releases API, picks the newest non-draft release with both universal x86-64 assets (`stockfish-windows-x86-64-universal.zip` and `stockfish-linux-x86-64-universal.tar.gz`), downloads and verifies archive SHA-256 (including GitHub asset digest), extracts both binaries and records their SHA-256s, probes the Linux binary UCI identity, then updates the AUTO-PIN block in [`scripts/fetch_stockfish_dev.py`](scripts/fetch_stockfish_dev.py) and [`config/stockfish_dev.lock.json`](config/stockfish_dev.lock.json). If anything changed, the workflow commits and pushes as `github-actions[bot]` (`chore(stockfish): auto-update to <tag> [skip ci]`).
- **Requirement:** repository Actions must be enabled; the workflow uses built-in `GITHUB_TOKEN` with `permissions: contents: write` (declared in YAML). If `main` is branch-protected, allow the Actions bot or convert the final step to a PR.
- **After an auto-update:** run `python scripts/fetch_stockfish_dev.py` locally to install the newly pinned Stockfish binary into `engines/stockfish-dev/` (`config/maxxen_auto.toml` and `config/maxxen_sf_dev.toml` already point there). Historical M7/M8 reports document the versions tested at the time; the live pin is always [`config/stockfish_dev.lock.json`](config/stockfish_dev.lock.json) (currently `stockfish-dev-20261229-8af363cd`).
- **Quick local check without downloading:** `python scripts/update_stockfish_dev.py --check` (prints current/latest tag and `STATUS=up_to_date|update_available`).

## CI & Repository Automation

- **CI** ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)): on push/PR to `main` and `workflow_dispatch` — Ubuntu C++20 Release build + headless `maxxen_fusion_tests`, `maxxen_config_uci_tests` (200 checks), `maxxen_supervisor_tests`, UCI auto-profile smoke asserting `uciok` + exact `auto_thread_profile` stderr line; Python 3.12 job runs `py_compile`, `test_update_stockfish_dev.py`, `test_run_sprt_llr.py`, pin/fetch checks, and clean-checkout `test_run_sprt_config.py` with gitignored `stage/` stubs. No secrets, no network-dependent tests.
- **Dependabot** ([`.github/dependabot.yml`](.github/dependabot.yml)): monthly grouped `github-actions` updates (Python scripts are stdlib-only, no pip manifest).
- **Templates & ownership:** [`.github/ISSUE_TEMPLATE/bug_report.yml`](.github/ISSUE_TEMPLATE/bug_report.yml), [`.github/ISSUE_TEMPLATE/feature_request.yml`](.github/ISSUE_TEMPLATE/feature_request.yml), [`.github/pull_request_template.md`](.github/pull_request_template.md), [`.github/CODEOWNERS`](.github/CODEOWNERS).
- **Governance:** [LICENSE](LICENSE) (MIT), [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md), [CONTRIBUTING.md](CONTRIBUTING.md), [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md), [SECURITY.md](SECURITY.md), [CITATION.cff](CITATION.cff), [CHANGELOG.md](CHANGELOG.md).

## Documentation

- **[MAXXEN 1.0.0 Master Knowledge Base](docs/MAXXEN_1.0.0_KNOWLEDGE_BASE.md)** — complete architecture, timeline, results, configs, repo guide, FAQ, glossary, website blueprint
- [MAXXEN 1.0.0 Master Engineering Plan](docs/MAXXEN_1.0.0_PLAN.md)
- [M0 Environment & Baselines Report](docs/M0_REPORT.md) · [M1 Level 1 Orchestrator Report](docs/M1_REPORT.md) · [M2 Level 2 Fusion Layer Report](docs/M2_REPORT.md) · [M3 Data Lake, Syzygy & Oracle Pipeline Report](docs/M3_REPORT.md) · [M4 Level 3 Ranker, Feature v2 & Syzygy Report](docs/M4_REPORT.md)
- [M5 Flywheel, Tuning, BT4 CUDA & SPRT Report](docs/M5_REPORT.md) · [M6 Deep BT4 CUDA Labeling, Deep-Ranker, GPU SPRT v4 & Profile B Release Report](docs/M6_REPORT.md) · [M7 SF-Only Pivot, SF dev-20261229 CPU SPRT & Final SF-Only Profile Report](docs/M7_REPORT.md) · [M8 Triumviratus 9.0 Integration, `triumvirate` Fusion Mode & Local Verification Report](docs/M8_REPORT.md)
- [Baseline Lockfile](config/baselines.lock) · [Stockfish Pin Manifest](config/stockfish_dev.lock.json) · [GitHub Repository](https://github.com/xmanya26911-bit/maxxenchess)

## Milestone History & Artifacts (M0–M8)

- **M0 (2026-12-28, `066bc63`):** portable toolchain, repo scaffold, immutable `baselines.lock` (SF19 `45bc8e49…` + `nn-1a298aa575a0.nnue`; Lc0 `fbe586b6…` + BT4-it332 `e6ada9d6…` & T1 nets; UHO book; CuteChess 1.5.1), 2-game smoke PASS, H: manifests.
- **M1 (`78aea25`):** Level 1 C++20 supervisor, UCI bridge, crash recovery, config/UCI engine swap; `test_m1_uci.py` 7/7 PASS.
- **M2 (`0d83317`):** Level 2 fusion (SF+Lc0 normalization, phase weights, gates, disagreement detector, JSONL `CandidateRecord v1`), `FusionMode`.
- **M3 (`513252b`):** 290-file 5-piece Syzygy (983,957,920 B), oracle-Q labeling pipeline, seed shard, early ranker baseline.
- **M4 (`e050659`):** Level 3 `MaxxenRanker` (`MAXXENRANKER 2`, 49 features, hidden 24 → `models/maxxen1.0.0.ranker` 17,195 B `4c5e99a1…`), Fathom Syzygy routing, 998-record SF+Lc0 dataset, parity `4.985e-12`, hybrid CuteChess match PASS.
- **M5 (`1956722`):** CUDA Lc0/BT4 labeling on Kaggle T4 (shards `oracle_q_m4run01_3000_bt4` 2,988 recs, `oracle_q_seed1000_bt4` 998 recs; shallow-depth caveat documented), `MiniBatchSize`→`MinibatchSize` fix, val-only tuning kept `weight_ranker=0.25`/`confidence_fallback_threshold=0.25`, GPU/CPU SPRT suite all LLRs inside ±2.944; 110 H: manifests (76 M5).
- **M6 (`f05f845`, tag `v1.0.0`; addendum `6987fd4`):** single-context `cuda-fp16` deep-BT4 labeling (1,000 ms/move, 2T, minibatch 16, MPV3) → `oracle_q_m4run01_3000_bt4_deep` (2,988 recs, median 315 visits, depth ≥5 55.7%), `oracle_q_seed1000_bt4_deep` (998 recs, median 305, 58.2%), round-2 `oracle_q_m6round02_3000_bt4_deep` (2,991 recs, median 337, 54.96%); deep ranker `models/maxxen1.0.0.deep_bt4.ranker` (34,856 B, `ced993d2…`, hidden 48, affine cal 1.3/2.05) beats M4/SF/deep L2 on deep combined test (`0.002358` blended / `0.002643` pure vs M4 `0.003858`), regresses T1 CPU (`0.004606` vs `0.003380`) → promoted as GPU/CUDA Profile B (`config/maxxen_gpu.toml`, `52f9af1a…`, BT4, 2T/MPV3/minibatch 16, ready 240 s, grace 25 s); default CPU `config/maxxen.toml` + M4 ranker unchanged. Round-2 unseen validation (n=481): `0.001015`/`0.000878` vs SF `0.001146`/L2 `0.001517`; all-3 combined (n=1068): `0.001753`/`0.001848` vs M4 `0.002497`/`0.002690`; 18 retrain candidates none beat `ced993d2…`. GPU SPRT v4 (T4, st=1.0): vs Lc0CUDA 16 g 6W/8D/2L (+88.74, LLR +0.226); vs SF19 8 g 1W/5D/2L (LLR −0.0795); ablation 4 g 1/3/0 (LLR +0.0818); minibatch probe 207 visits/depth 6 vs 112/depth 5 (+84.8%). 170 H: manifests.
- **M7 (`7c18bb3`, parents `5bfdacf`, `73d4909`):** SF-only pivot (`engines.lc0.enabled=false`, hybrid path `w_sf=1.00 w_lc0=0.00`), `config/maxxen_sf.toml` (SF19 control), `config/maxxen_sf_dev.toml` (SF dev `dev-20261229-8af363cd` 4T/512 MPV1 MO30, 5-piece Syzygy `probe_depth=1`/`50move_rule=1`, Lc0/ranker off), `scripts/fetch_stockfish_dev.py`; paired local 40 g favored Profile A MPV1+Syzygy (14/21/5, +79.53, LLR +0.544) over MPV3+mp1raw+Syzygy (14/14/12, +17.39, LLR +0.062); dedicated SF-only ranker negative (not promoted); final SPRT crossing 352 g **+63.88 Elo / LLR +3.3415** vs SF19 (v12–v16 tables in [M7 Report](docs/M7_REPORT.md)); local 160 g Syzygy arm `+37.05 Elo / LLR +0.8238` directional only; protected profiles unchanged.
- **M8 (`5bced61`, Option B `5e5af41`):** `[engines.triumviratus]`, `fusion.mode="triumvirate"` (SF + Tri + optional Lc0; phase weights, `tri_missing_penalty`, `tri_agreement_bonus`, mate/floor gates, optional `use_tri_wdl`, ranker gated unless `tri_ranker_compat=true`), additive JSONL `tri_*`/`w_tri`/`tri_available` fields, `config/maxxen_triumvirate.toml` (SF dev 2T/512 MPV2 + Tri 9.0 2T/512 MPV2, 4T total, Lc0/ranker off, 5-pc Syzygy), `scripts/fetch_triumviratus.py`, `run_sprt.py` `maxxen_vs_tri`/`maxxen_vs_opp` + `--opp-exe/--opp-name/--opp-file`/`--internal-tri-exe`/`--tri-*`, `tests/test_supervisor_tri.cpp`, `docs/M8_REPORT.md`; **Option B** `config/maxxen_auto.toml` + `--thread-budget`/`MAXXEN_THREAD_BUDGET`/hardware concurrency (SF-latest-only auto, `tri/lc0/ranker` always off); verification `CONFIG_UCI_UNIT_TESTS_PASS checks=200`, `SUPERVISOR_TRI_TESTS_PASS`, M8 local smoke PASS, `M8_AUTO_THREAD_PROFILE_SMOKE_PASS`; honest pilot outcome a1–a4 as tabulated above.
- **Stockfish auto-update (`5a5c653`):** workflow + updater + lock manifest; schedule now **monthly `23 6 1 * *` ≈ every 30 days** (see above).
- **Repository polish & release `v1.0.1` (`main`):** MIT license, third-party notices, contributing/code-of-conduct/security/citation/changelog, gitattributes/editorconfig, CI workflow, Dependabot, issue/PR templates, CODEOWNERS, `.gitignore` local Kaggle helper ignore, refreshed README + master knowledge base; tagged `v1.0.1` on the final release commit (historical `v1.0.0` remains M6 `f05f845`).

## Verification

```powershell
# C++ unit tests (build first; Windows .exe, Linux no suffix)
.\build\maxxen_config_uci_tests.exe    # CONFIG_UCI_UNIT_TESTS_PASS checks=200
.\build\maxxen_fusion_tests.exe        # FUSION/RANKER/SYZYGY tests (asset tests skip cleanly if files absent)
.\build\maxxen_supervisor_tests.exe    # SUPERVISOR_TRI_TESTS_PASS

# Python stdlib CI tests
Get-ChildItem scripts\*.py, tests\*.py | ForEach-Object { python -m py_compile $_.FullName }
python tests\test_update_stockfish_dev.py
python tests\test_run_sprt_llr.py
python tests\test_run_sprt_config.py   # needs gitignored stage/ fixtures (see .github/workflows/ci.yml) + MAXXEN_HOME

# Optional full local integration (requires local engines/rankers/datasets)
python tests\test_m1_uci.py
python tests\test_m2_fusion.py
python tests\test_m3_pipeline.py
python tests\test_m4_ranker.py
python tests\test_ranker_parity.py --model models\maxxen1.0.0.ranker --data stage\labeled\oracle_q_seed1000_v2.jsonl.gz
python tests\test_m4_end_to_end.py --skip-match
python tests\test_ranker_parity.py --model models\maxxen1.0.0.deep_bt4.ranker --data stage\labeled\oracle_q_m4run01_3000_bt4_deep.jsonl.gz --limit 80
python scripts\eval_ranker.py --model models\maxxen1.0.0.deep_bt4.ranker --data stage\labeled\oracle_q_m4run01_3000_bt4_deep.jsonl.gz stage\labeled\oracle_q_seed1000_bt4_deep.jsonl.gz --split test --blend-weight 0.25 --threshold 0.25
python scripts\validate_oracle_record.py stage\labeled\oracle_q_m4run01_3000_bt4.jsonl.gz

# Data lake manifest verification (H: mounted)
python scripts\lake_sync.py --verify-manifest H:\MAXXENCHESS\manifests\labeled-oracle-q-m5-m4run01-3000-bt4.json
python scripts\lake_sync.py --verify-manifest H:\MAXXENCHESS\manifests\ranker-m6-deep-bt4-release.json
python scripts\lake_sync.py --verify-manifest H:\MAXXENCHESS\manifests\baseline-lock-m6.json
```

## License & Citation

MAXXEN 1.0.0's own source, configs, scripts, tests, and docs are **MIT-licensed** ([LICENSE](LICENSE)). Vendored [`third_party/chess/chess.hpp`](third_party/chess/chess.hpp) (Disservin, MIT) and [`third_party/fathom/`](third_party/fathom/) (MIT) retain their upstream licenses. External engines and tools (Stockfish, Lc0, Triumviratus 9.0, CuteChess 1.5.1) are separate GPL-3.0 executables downloaded at runtime and **not redistributed** in this repository — see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). If you use MAXXEN in research, cite it via [CITATION.cff](CITATION.cff).
