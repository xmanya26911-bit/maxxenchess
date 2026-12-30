# MAXXEN 1.0.0 — Master Knowledge Base & Website Sourcebook

> **Document status:** Single source of truth for website builders, future AI agents, and maintainers.
> **Repository:** `https://github.com/xmanya26911-bit/maxxenchess` (branch `main`) · local `D:\MAXXENCHESS`
> **Latest release tag:** `v1.0.1` → final `main` release commit (includes M7 SF-only profile, M8 Triumviratus/Option B, monthly Stockfish auto-update, CI/governance polish, and this knowledge base; see [GitHub Releases](https://github.com/xmanya26911-bit/maxxenchess/releases/tag/v1.0.1)). Historical tag: `v1.0.0` → `f05f845` (M6, 2026-12-29).
> **Code baseline at writing:** `v1.0.1` release commit on `main` (run `git log -1` for the SHA; follows `5a5c653`), adding LICENSE, THIRD_PARTY_NOTICES, CONTRIBUTING, CODE_OF_CONDUCT, SECURITY, CITATION.cff, CHANGELOG, .gitattributes, .editorconfig, `.github/workflows/ci.yml`, Dependabot, issue/PR templates, CODEOWNERS, monthly Stockfish auto-update schedule, refreshed README and this file. Everything below is verified against git history, reports, configs, and hashes.
> **Compiled:** 2026-12-30 (UTC) from verified repository evidence and `stage/knowledge_dumps/*.md`. Where a fact is dynamic or workspace-dependent it is explicitly tagged **[DYNAMIC]** or noted with its scope.

---

## Table of Contents

1. [Executive Snapshot / TL;DR](#1-executive-snapshot--tldr)
2. [Origin Story & Mission](#2-origin-story--mission)
3. [What MAXXEN 1.0.0 Is](#3-what-maxxen-100-is)
4. [Complete Timeline (M0 → M8 → Option B → Auto-Update → Repo Polish)](#4-complete-timeline)
5. [Architecture & How It Works](#5-architecture--how-it-works)
6. [Engines, Profiles, Configs & Models Matrix](#6-engines-profiles-configs--models-matrix)
7. [Verified Results & Exact Numbers (Scope + Caveats)](#7-verified-results--exact-numbers)
8. [Why Beating Latest Stockfish at Equal Resources Is Unrealistic Today](#8-why-beating-latest-stockfish-at-equal-resources-is-unrealistic-today)
9. [Repository Guide for Future Agents & Maintainers](#9-repository-guide-for-future-agents--maintainers)
10. [FAQ & Glossary](#10-faq--glossary)
11. [Website Blueprint](#11-website-blueprint)
12. [Source-of-Truth Index & Maintenance Notes](#12-source-of-truth-index--maintenance-notes)

---

## 1. Executive Snapshot / TL;DR

**MAXXEN 1.0.0** is a C++20 hybrid chess engine system and single UCI engine (`maxxen-1.0.0`) that supervises independently updateable external UCI engines, merges their MultiPV candidates through a configurable phase-aware fusion layer with 5-piece Syzygy tablebase support, logs structured candidate records (`CandidateRecord v1` JSONL), and optionally applies the trained `MaxxenRanker` candidate-ranking MLP. It is a **supervisor + fusion wrapper**, not a from-scratch search/evaluation algorithm.

- **All three levels ship in 1.0.0:** Level 1 (process supervisor + UCI bridge), Level 2 (fusion layer, routing, disagreement logging, Syzygy), Level 3 (`MaxxenRanker` trained MLP). Engines and ranker weights stay independently swappable via config/data files.
- **Recommended base profile — Option B (`config/maxxen_auto.toml`):** runs **official Stockfish latest only** through the SF-only hybrid path. Automatic thread budget: `< 8` threads → `min(4, budget)` Stockfish threads, MultiPV 1; `>= 8` threads → 8 Stockfish threads, MultiPV 1; Triumviratus, Lc0, and ranker are off and `fusion.mode = "hybrid"`. No GPU required.
- **Optional / historical profiles preserved:** M4 CPU+Lc0 hybrid (`config/maxxen.toml`), M6 GPU/CUDA deep-BT4 hybrid (`config/maxxen_gpu.toml`), M7 SF19-only control (`config/maxxen_sf.toml`), M7 final SF-only release (`config/maxxen_sf_dev.toml`), and M8 optional three-engine Triumvirate (`config/maxxen_triumvirate.toml`, SF dev + Triumviratus 9.0).
- **Only one verified SPRT bound crossing (M7):** internal official Stockfish `dev-20261229-8af363cd` wrapped in SF-only MAXXEN (4T/512 MB, MultiPV 1, Move Overhead 30 ms, ranker off, Syzygy off) vs opponent official Stockfish 19 (4T/512 MB, MultiPV 1, no Syzygy), 1 s/move, UHO-200 seed `20261229`, Kaggle 4 vCPU — **pooled v13..v16 main arm: 352 games, 125W/166D/61L (59.09%), Elo +63.88 (CI95 [+37.74, +90.76]), CuteChess BayesElo SPRT LLR +3.3415 ≥ +2.944**.
- **Honesty boundaries:** the M7 result is a **newer Stockfish version vs older Stockfish 19**, equal resources, 1 s/move — **not** proof that MAXXEN beats latest Stockfish or Leela at equal resources. Same-version wrapper controls are ~50% (120 g: 50.83%, LLR +0.0144; 112 g: 52.23%, LLR +0.1970). M8 2T+2T Triumvirate pilot (8 games/arm) was provisionally negative/neutral (a1 0W/4D/4L, LLR −0.3247; a2 2W/2D/4L, LLR −0.0849); **no strength claim over latest Stockfish dev or Triumviratus 9.0**. No “world #1” claim.
- **Automation:** GitHub Actions CI (Ubuntu C++20 build + headless unit tests + UCI smoke; Python 3.12 stdlib tests) and a monthly Stockfish Auto-Update workflow (`cron: "23 6 1 * *"`, 1st of month 06:23 UTC ≈ every 30 days; manual `workflow_dispatch` with `dry_run`; SHA-256 verified Windows + Linux universal pins).

### Key verified stats strip

| Stat | Value | Scope |
|---|---:|---|
| Final M7 SPRT pool | **352 games** | v13..v16 main dev-eq, 44 slices s0..s172 = 176 UHO openings, 0 overlaps |
| Score / W-D-L | **59.09%** · **125W/166D/61L** | SF dev-20261229-8af363cd vs SF19, 4T/512 MPV1, 1 s/move |
| Elo estimate | **+63.88** CI95 [+37.74, +90.76] | CuteChess BayesElo |
| SPRT LLR | **+3.3415** (bound +2.944) | `elo0=0, elo1=10, alpha=beta=0.05` |
| Wrapper control (same version) | **50.83%** over 120 g (LLR +0.0144) | Internal SF19 vs opponent SF19 |
| Local 5-piece Syzygy arm | **160 g**, 55.31%, **+37.05 Elo**, LLR **+0.8238** | Directional only (CI includes 0; Maxxen-only Syzygy asymmetry) |
| M8 Triumvirate pilot (8 g/arm) | a1 0/4/4 (LLR −0.3247), a2 2/2/4 (−0.0849), a3 3/4/1 (+0.1080), a4 2/5/1 (+0.0605) | Provisional negative/neutral; NOT an SPRT crossing |
| Deterministic fusion parity | 0 chosen/phase mismatches across 5,063 logged decisions; max \|fused diff\| ≈ 5e-7 | Smoke 173, offline 136, local 2,035 (6 jobs), Kaggle 2,719 |
| Data lake manifests | **1,121** SHA-256 verified manifests on `H:\MAXXENCHESS\manifests\` | **[DYNAMIC]** observed 2026-12-30 |
| C++ unit checks | `maxxen_config_uci_tests` **200 checks** PASS; fusion/ranker/Syzygy PASS; `maxxen_supervisor_tests` PASS | Local + CI |

---

## 2. Origin Story & Mission

- **Plan:** The project began from [`docs/MAXXEN_1.0.0_PLAN.md`](MAXXEN_1.0.0_PLAN.md), a locked C++20 engineering plan to ship **one complete strongest architecture in one release** — Level 1 orchestration, Level 2 fusion/integration, and Level 3 trained `MaxxenRanker` intelligence — with **no artificial 2.0.0 dependency**. Underlying engines and model weights remain independently updateable.
- **Locked contracts:** Orchestrator language C++20; deliverable `maxxen-1.0.0` UCI engine playable in Arena/CuteChess; immutable pinned baselines in `config/baselines.lock`; authoritative data lake `H:\MAXXENCHESS\` (6.5 TB quota, FUSE-rclone / Hugging Face Storage); local execution `D:\MAXXENCHESS`; code/releases on GitHub (no bulk data); Kaggle GPUs for CUDA labeling/SPRT; portable toolchain on `D:`.
- **Original strength objective:** “Honest External Elo (SPRT): beat both parents (Stockfish 19 and latest Lc0) under verified testing.”
- **Realism guardrail (built into the plan):** top engines are close to the practical ceiling; frontier releases often battle for +5–20 Elo. Beating both parents is already a major milestone; “far differences” (+300–500 Elo) are **not** promised unless measured in SPRT. Claim victory only when SPRT accepts the hypothesis (`LLR ≥ +2.944`) and confidence bounds support it, with exact hardware/resources disclosed and dual-ledger reporting (System SPRT + ablation/resource-normalized SPRT).
- **Environment reality (M0):** local Windows host Ryzen 5 5600GT (6C/12T, AVX2), 7.4 GB RAM, AMD Radeon iGPU (no CUDA), `D:` NTFS with ~785.7 GB free; portable WinLibs MinGW-w64 GCC 16.2.0, CMake 4.5.2, Ninja 1.13.2 under `tools/`; CuteChess CLI 1.5.1; Kaggle free tier (Tesla T4 for GPU work; 4 vCPU Xeon for CPU work); `H:` data lake.
- **Strategic evolution:** started as Stockfish 19 + Lc0 GPU/CPU hybrid (M0–M6); pivoted in M7 to a Stockfish-only CPU plan (newer official Stockfish dev + 5-piece Syzygy), which produced the project's first SPRT bound crossing; integrated optional Triumviratus 9.0 in M8, then adopted **Option B** (SF-latest-only automatic thread-budget base) after the 2T+2T split proved provisionally negative/neutral.

---

## 3. What MAXXEN 1.0.0 Is

- **Single C++20 UCI engine (`maxxen-1.0.0` / `maxxen-1.0.0.exe`)** that wraps and supervises independently updateable external UCI engines; it does not implement its own NNUE or MCTS search.
- **Level 1 — Process Supervisor + UCI Bridge:** `src/process.cpp` (Windows `CreateProcessW` + POSIX `fork`/`execvp` pipes, `SIGPIPE` ignored), `src/uci_engine.cpp`, `src/engine_supervisor.cpp`, `src/time_manager.cpp`. Spawns/health-checks/restarts engines (`stockfish`, optional `lc0`, optional `triumviratus`), configures engine options (`Threads`, `Hash`, `MultiPV`, `Move Overhead`/`MoveOverheadMs`, `UCI_ShowWDL`, `SyzygyPath`/`SyzygyProbeLimit`/`SyzygyProbeDepth`/`Syzygy50MoveRule`, `EvalFile`), runs parallel searches, handles crash/hang fallback and optional consensus early-stop. UCI options exposed: `PrimaryEngine`, `Move Overhead`, `ConfigFile`, `StockfishPath`, `Lc0Path`, `Verbose`, `FusionMode` (`hybrid`/`single`/`stockfish_only`/`lc0_only`/`triumvirate`), `TriumviratusPath` (M8).
- **Level 2 — Fusion Layer:** `src/fusion.cpp` + `src/logger.cpp` + `src/syzygy.cpp`. Candidate merge and expected-score normalization, phase-aware weights, disagreement detection, safety gates, optional 5-piece Syzygy root/non-root override, opening book support, telemetry, and `CandidateRecord v1` JSONL logging (`schemas/candidate_record_v1.json`).
- **Level 3 — `MaxxenRanker`:** `src/ranker.cpp` + `models/*.ranker`. Compact MLP (`MAXXENRANKER 2` text weights, 49 features, hidden 24 for M4 CPU model or 48 for M6 deep-BT4 GPU model; ~2.4 µs/position) with confidence fallback and tactical safety gates; loaded from `models/` without recompiling.
- **Asset model:** External engines, NNUE nets, opening books, Syzygy tablebases, ranker `.ranker` weights, and datasets are **gitignored and never redistributed**; they are fetched with SHA-256 verification or installed separately and archived on the `H:` data lake. MAXXEN's own code/docs are MIT; bundled `third_party/` libraries are MIT; external engines and tools (Stockfish, Lc0, Triumviratus 9.0, CuteChess CLI) are separate GPL-3.0 executables (see `THIRD_PARTY_NOTICES.md`).

---

## 4. Complete Timeline

All dates from `git log` (UTC dates) and milestone reports.

| Milestone / Event | Date (UTC) | Commit(s) | Main work & outcome |
|---|---|---|---|
| Initial commit | 2026-12-28 | `d53f54e` | Empty public repo `xmanya26911-bit/maxxenchess` |
| **M0 — Environment, repo, baselines lock** | 2026-12-28 | `066bc63` | Toolchain, `config/baselines.lock` (Stockfish 19 `sf_19` `edb0d9db…` + `nn-1a298aa575a0.nnue`; Lc0 pinned commit `fbe586b6…` / `v0.33.0-rc0` + BT4-it332 & T1 nets; UHO book; CuteChess 1.5.1), `lake_sync.py`, `env.ps1`, M0 report, 2-game CuteChess smoke PASS |
| **M1 — Level 1 orchestrator** | 2026-12-28 | `78aea25` | `process.cpp`, `uci_engine.cpp`, `engine_supervisor.cpp`, `time_manager.cpp`, `config.cpp`, `main.cpp`; crash/hang fallback; config swap without rebuild; `test_m1_uci.py` 7/7 PASS |
| **M2 — Level 2 fusion** | 2026-12-28 | `0d83317` | Vendored `third_party/chess/chess.hpp` (Disservin, MIT); SF/Lc0 expected-score normalization (`k=0.00368208`), phase classification, weights, safety floor, disagreement detection, deterministic tie-break, `FusionMode`, `CandidateRecord v1` JSONL |
| **M3 — Data lake, Syzygy, oracle pipeline** | 2026-12-28/29 | `513252b` | 290 Syzygy 3-4-5 files (983,957,920 B); `collect_positions.py`, `oracle_label.py`, `schemas/oracle_candidate_v1.json`, seed shard 599 labeled positions, early ranker baseline (`MAXXENRANKER 1`) |
| **M4 — Level 3 MaxxenRanker + Fathom Syzygy** | 2026-12-28/29 | `e050659` | Vendored `third_party/fathom/` (MIT); `src/syzygy.cpp`; `MAXXENRANKER 2` 49-feature v2 MLP hidden 24 (`models/maxxen1.0.0.ranker`, 17,195 B, SHA `4c5e99a1…`); SF14/p18 + T1-Lc0 998-record dataset; parity 4.985e-12; hybrid CuteChess match PASS; `run_sprt.py` |
| **M5 — Flywheel, tuning, BT4 CUDA, SPRT suite** | 2026-12-28 | `72b7bea`..`3ee3585`, `1956722` | POSIX portability, Kaggle CPU/GPU kernels, pinned Lc0 CUDA build (`fbe586b6…`), BT4-it332 verified on T4, `MinibatchSize` casing fix (`MiniBatchSize`→`MinibatchSize`), shallow BT4 shards (2,988 + 998 recs), val-only tuning confirmed defaults `weight_ranker=0.25`, `confidence_fallback_threshold=0.25`; GPU/CPU SPRTs all inside ±2.944; 110 H: manifests at M5 end (76 M5) |
| **M6 — Deep-BT4 GPU profile, GPU SPRT v4, release locks, tag `v1.0.0`** | 2026-12-29 | `f05f845` (tag `v1.0.0`), addendum `6987fd4` | Single-context `cuda-fp16` Lc0 labeling (`ready_timeout` grace, 1,000 ms/move, 2T, MPV3, minibatch 16) → deep shards (medians 315/305/337 visits, depth≥5 ~55–58%); deep ranker `models/maxxen1.0.0.deep_bt4.ranker` (34,856 B, SHA `ced993d2…`, hidden 48, affine cal 1.3/2.05); GPU Profile B `config/maxxen_gpu.toml`; CPU default `config/maxxen.toml` + M4 ranker untouched; GPU SPRT v4 (all LLRs inside ±2.944); round-2 unseen validation confirmed `ced993d2…` (18 retrain candidates none better); 170 H: manifests |
| **Wave-1 optimization** | 2026-12-29 | `dd50aa6`, `3328128`, `dfba97c`, `e5cb3db`, `a4cd30b` | Fair-match SPRT controls, clock-mode/early-stop fixes, opt-in `sf_mpv1_compat`/trust penalty, Lc0 `MoveOverheadMs`/`SyzygyPath` + multiplexing profiles, CuteChess BayesElo LLR reproduction (`+0.5` Jeffreys prior; bounds ±2.944) + unit tests |
| **M7 — SF-only pivot & release** | 2026-12-29/30 | `5bfdacf` (`maxxen_sf.toml`), `73d4909` (`--internal-sf-exe`), **`7c18bb3`** (release) | Removed Lc0 from active play (`engines.lc0.enabled=false`, hybrid mode `w_sf=1.00 w_lc0=0.00`), official SF `dev-20261229-8af363cd` acquired, `config/maxxen_sf_dev.toml` (4T/512 MPV1 MO30, ranker/Lc0 off, 5-piece Syzygy), `scripts/fetch_stockfish_dev.py`; long Kaggle CPU SPRT v12–v16 crossed +2.944 (final 352 g +63.88 Elo, LLR +3.3415 vs SF19); local Syzygy arm 160 g +37.05 (LLR +0.824, directional); dedicated SF-only ranker negative → ranker OFF |
| **M8 — Triumviratus 9.0 + Option B** | 2026-12-30 | **`5bced61`** (Tri integration), **`5e5af41`** (Option B) | `[engines.triumviratus]`, `fusion.mode="triumvirate"`, additive telemetry/JSONL `tri_*` fields, `config/maxxen_triumvirate.toml`, `scripts/fetch_triumviratus.py`, `run_sprt.py` generic opponent/Tri flags, `tests/test_supervisor_tri.cpp`; offline parity 5e-7; M8 8-game/arm pilot provisionally negative/neutral; Option B `config/maxxen_auto.toml` + `--thread-budget` / `MAXXEN_THREAD_BUDGET` / hardware concurrency → SF-latest-only auto (4T→4T MPV1, ≥8T→8T MPV1, tri/lc0/ranker off); 200 config checks PASS |
| **Stockfish auto-update workflow** | 2026-12-30 | **`5a5c653`** | `.github/workflows/stockfish-auto-update.yml` + `scripts/update_stockfish_dev.py` + `config/stockfish_dev.lock.json` + `tests/test_update_stockfish_dev.py`; auto-pins official SF dev release (initial cron every 6 h, changed to monthly in polish) |
| **Repository polish & release `v1.0.1`** | 2026-12-30 | repo-polish commit on `main` (tagged `v1.0.1`; see GitHub Releases) | MIT `LICENSE`, `THIRD_PARTY_NOTICES.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md` (Contributor Covenant v2.1), `SECURITY.md`, `CITATION.cff`, `CHANGELOG.md`, `.gitattributes`, `.editorconfig`; `.github/workflows/ci.yml`, `.github/dependabot.yml`, issue templates, PR template, `CODEOWNERS`; `.gitignore` updated (`/scripts/kaggle_acc2*.py`, helpers moved to `stage/kaggle_acc2/`); auto-update cron aligned to monthly `"23 6 1 * *"` (~30 days); refreshed `README.md` + this knowledge base |

---

## 5. Architecture & How It Works

### 5.1 High-level architecture

```mermaid
flowchart TD
    UCI["Arena / CuteChess via UCI"] --> FRONT["maxxen-1.0.0 UCI Frontend + Session Controller"]
    FRONT --> CFG["Config loader (TOML) + Option B auto thread profile"]
    CFG --> SUP["Engine Supervisor (Level 1)"]
    SUP --> SF["Stockfish child process (latest dev / SF19)"]
    SUP --> LC0["Lc0 child process (optional)"]
    SUP --> TRI["Triumviratus 9.0 child process (optional)"]
    SF --> CAND["Candidate Collector + Expected-score Normalizer"]
    LC0 --> CAND
    TRI --> CAND
    CAND --> FUSE["Fusion Arbiter (Level 2): phase weights, agreement bonus, gates"]
    CAND --> RANK["MaxxenRanker MLP (Level 3, optional)"]
    RANK --> FUSE
    SYZ["5-piece Syzygy (Fathom) root/non-root"] --> FUSE
    FUSE --> MOVE["UCI bestmove + telemetry info string"]
    FUSE --> LOG["CandidateRecord v1 JSONL -> D: stage -> H: data lake"]
```

```text
UCI GUI ──▶ maxxen-1.0.0 (C++20)
              ├─ Config (config/*.toml) + --config / --thread-budget / MAXXEN_THREAD_BUDGET / MAXXEN_HOME
              ├─ Level 1: EngineSupervisor ──▶ [stockfish] [lc0?] [triumviratus?]
              ├─ Level 2: Fusion (expected score, phase weights, gates, Syzygy, telemetry, JSONL)
              └─ Level 3: MaxxenRanker (models/*.ranker, optional logit blend)
```

### 5.2 Process / UCI / timing

- Standard UCI command loop (`uci`, `isready`, `ucinewgame`, `position`, `go`, `stop`, `ponderhit`, `quit`, `setoption`) with searches on a worker thread so `stop`/`quit` stay responsive.
- `GoParams` / `TimeBudget`: handles `movetime`, `depth`/`nodes`, clock (`wtime/btime/winc/binc/movestogo`), `infinite`/`ponder`; derives soft budgets and hard watchdog timeouts; engine clock args passed through so children use their own time management (Wave-1 fix).
- Crash/hang handling: child exit/EOF detected while searching → lazy restart and synchronous fallback chain (`stockfish → triumviratus → lc0` when enabled); optional `consensus_early_stop` (default off).
- Triumviratus handshake tolerates `info string ...` startup lines before `uciok`/`readyok`.
- CLI: `maxxen-1.0.0 [--config <toml>] [--thread-budget N]` (also `--thread-budget=N`).

### 5.3 Fusion formula, weights, gates, modes

**Modes:** `hybrid` (SF + optional Lc0; used by SF-only profiles with Lc0 disabled), `single`, `stockfish_only`, `lc0_only`, and M8 `triumvirate` (SF + Triumviratus + optional Lc0).

1. **Candidate merge:** canonical UCI moves across engines; duplicate moves keep lowest rank per engine; if an engine's `bestmove` is absent from its MultiPV list it is injected as rank 1 with expected score `0.5`.
2. **Expected score per candidate/engine (0…1):**
   - Stockfish: mate → `1.0`/`0.0` (mate 0 → `0.5`); cp → logistic `1 / (1 + exp(-0.00368208 · cp))`; optional `use_sf_wdl` uses SF WDL `wdlWin + 0.5·wdlDraw`.
   - Triumviratus: same cp/mate logistic scale; optional `use_tri_wdl` (`wdlWin + 0.5·wdlDraw` when present).
   - Lc0: WDL score `wdlWin + 0.5·wdlDraw`, else mate/cp logistic (`use_lc0_cp` opt-in for cp fallback instead of Q/policy).
3. **Missing-candidate penalty:** `exp_E = clamp01(bestExp_E − penalty_E)`, default `missing_penalty = 0.08`; Triumviratus uses `tri_missing_penalty` if `>= 0` else `missing_penalty`; optional clamp to engine's last-ranked expected score when `missing_penalty_clamp = true`.
4. **Phase classification:** `tactical` if SF/Tri top has non-zero mate, or top/second margin `>= tactical_margin_cp` (90), or forcing top (capture/check/promotion) with margin `>= 40`, or `sf_mpv1_compat` + single-candidate forcing top; else `opening` (`fullmove <= 8`), `endgame` (`nonPawnMaterial <= 13`), else `middlegame`.
5. **Phase weights:** unavailable engines zeroed and remaining weights normalized to `1.0`.
   - Hybrid default (`maxxen.toml`): SF/Lc0 opening `.50/.50`, middlegame `.40/.60`, tactical `.80/.20`, endgame `.70/.30`.
   - M7 SF-only (`maxxen_sf_dev.toml`, `maxxen_auto.toml`): SF/Lc0 `.55/.45`, `.70/.30`, `.85/.15`, `.80/.20` (Lc0 disabled → runtime SF `1.00`).
   - Triumvirate (`maxxen_triumvirate.toml`): SF/Tri `.50/.50`, `.55/.45`, `.70/.30`, `.60/.40`.
6. **Base score:** `base = wSf·sfExp + wTri·triExp + wLc0·lc0Exp`; agreement bonuses: `+0.01` once when Lc0 agrees (hybrid / with SF or Tri in triumvirate), `tri_agreement_bonus = 0.01` when the move appears in both SF and Tri.
7. **Safety gates:** SF floor penalty (`+0.35` if drop from SF top `> tactical_floor_cp` 300), SF mate safety (`+0.50` if SF top mates and candidate lacks winning mate), losing-mate penalty (`+1.0`); optional `sf_mpv1_compat`/`sf_mpv1_trust_penalty`/`sf_mpv1_trust_cp` (100). Triumvirate analogs: `tri_floor_penalty` (+0.35), `tri_mate_penalty` (+0.50), `tri_losing_mate` (+1.0).
8. **Syzygy:** root ≤5-piece exact WDL/DTZ takes precedence and resets ranker weight to 0 for that move; non-root tablebase WDL applies ±0.05.
9. **Ranker blend (Level 3):** `final = (1 − w_rank_eff)·base + w_rank_eff·sigmoid(logit) − gatePenalty`, default `weight_ranker = 0.25`; `confidence_fallback_threshold = 0.25` disables the ranker on low-confidence positions; Syzygy root bypass; in `triumvirate` mode ranker is gated off unless `tri_ranker_compat = true` (old Lc0-trained models are out-of-distribution without Lc0 features).
10. **Tie-break:** deterministic — both-agreed → `sfRank` → `triRank` → `lc0Rank` → move string.
11. **Source labels:** `fusion-consensus` if chosen equals the top-1 move of all active engines (SF & Tri, plus Lc0 if enabled), else `fusion-level2` / `fusion-triumvirate` when ≥2 engines available, else single engine (`stockfish`/`triumviratus`/`lc0`). `disagree=1` with `move_mismatch` or `eval_gap` (`disagreement_eval_gap_cp = 80`).
12. **Known edge-case semantics (M8 audit):** negative-mate double gate can score a losing mate `−1.99` when both engines agree (vs `−1.0` single engine); rank-2 agreement bonus can pick a common rank-2 move over disjoint top-1 moves; `fusion-consensus` flag means *chosen equals the top-1 move of every active engine*, not merely top-1 agreement; with MPV1 under default weights, fusion degenerates to SF top-1 (MPV1 default: all 33/33 disagreement positions choose SF top-1 → 33/0/0 SF-top/Tri-top/other; total 103 agree + 33 SF-top) because `wSf >= wTri` and only one candidate exists.

### 5.4 Telemetry & JSONL schema

- **Stdout telemetry (`info string maxxen ...`):**
  - M1: `engine=<name> primary=<name> fallback=<0|1> time_ms=<ms>`.
  - Hybrid/single: `engine=fusion-consensus|fusion-level2|stockfish|... primary=... mode=hybrid|single time_ms=... class=opening|middlegame|tactical|endgame src=... disagree=0|1 reason=none|move_mismatch|eval_gap w_sf=... w_lc0=... ranker=... w_rank=... syz=... chosen=... merged=...`.
  - Triumvirate adds `w_tri=... tri=1` (existing hybrid/single strings remain byte-identical).
- **Stderr:** `[maxxen] syzygy loaded: <path> max_pieces=5`; `maxxen1.0.0.ranker weight=...` when ranker loads; `[maxxen] auto_thread_profile budget=<B> branch=sf_only sf_threads=<T> mpv=1 tri=off mode=hybrid` (Option B); `engine exited while searching` on crash fallback.
- **JSONL (`schemas/candidate_record_v1.json`, additive):** top-level required `schema_version`, `record_id`, `game_id`, `ply`, `fen`, `candidates`, `is_disagreement`; emitted context/log fields include `phase`, `disagreement_reason`, `engine_lock_hash` (SHA-256 of `config/baselines.lock`), `time_budget_ms`, and the `fusion` object (schema also defines optional `move_history_hash` and `labels`: `oracle_best_move`, `oracle_scores`, `game_outcome_wdl`, `label_source`). Emitted candidate fields (`src/logger.cpp`): `move_uci`, `sf19_rank`, `sf19_cp`, `sf19_mate`, `sf19_depth`, `sf19_wdl`, `sf19_pv`, `lc0_rank`, `lc0_policy` (always `null`), `lc0_q`, `lc0_cp`, `lc0_mate`, `lc0_depth`, `lc0_wdl`, `lc0_visits`, `tri_rank`, `tri_cp`, `tri_mate`, `tri_depth`, `tri_nodes`, `tri_wdl`, `tri_pv`, `tri_score`, `in_tri`, `syzygy_wdl`, `syzygy_dtz`, `tactical_flags`, `fused_score`, `ranker_logit`, `ranker_prob`, `ranker_used`. SF/Lc0 presence is expressed by nullable `sf19_rank` / `lc0_rank` (there are **no** `in_sf`/`in_lc0` booleans in JSONL; `in_tri` is the only engine-presence boolean). Emitted `fusion` keys: `engine_source`, `chosen_move`, `weight_sf`, `weight_tri`, `tri_available`, `weight_lc0`, `ranker_weight`, `ranker_used`, `syzygy_used`, `merged_count`. M8 additive Tri fields: per candidate `tri_rank`, `tri_cp`, `tri_mate`, `tri_depth`, `tri_nodes`, `tri_wdl`, `tri_pv`, `tri_score`, `in_tri`; fusion adds `weight_tri` (0.0 when non-Tri) and `tri_available` (false when non-Tri). Existing records stay valid; schema `required` unchanged.

### 5.5 Syzygy 5-piece tablebases

- 290 files (145 WDL `.rtbw` + 145 DTZ `.rtbz`, 3-4-5 pieces), 983,957,920 B (938.4 MiB) in `bench/syzygy/` + `syzygy_345_manifest.json` (SHA `21a31e2aee9b01646c0c19cd0f426aea948ab8e20638d7190d99a4e9d0d7f42c`), downloaded/verified by `scripts/download_syzygy.py` from `https://tablebase.lichess.ovh/tables/standard/`.
- Wrapped via vendored MIT Fathom (`src/syzygy.cpp`, static CMake target `fathom`, `TB_NO_THREADS`): `probeWdl` (STP POV `[-2,+2]`) and `probeAfterMove` (mover POV WDL/DTZ).
- Passed to Stockfish/Triumviratus through UCI (`SyzygyPath`, `SyzygyProbeLimit`, `SyzygyProbeDepth`, `Syzygy50MoveRule`; SF-only profiles use `probe_depth=1`, `50move_rule=1`); root override also applied by the fusion layer. Local `bench/syzygy` inventory: 291 entries including the manifest file (290 tablebase files).

### 5.6 MaxxenRanker model schema

- Format: `MAXXENRANKER 2` text weight file (header magic + schema version 2 + feature list + dimensions + folded `W1/b1/W2/b2`); Python writer `scripts/ranker_features.py`, C++ loader `src/ranker.cpp` (bit-consistent, parity ~5e-12).
- Dimensions: 49 features (v2), hidden 24 (M4 CPU `4c5e99a1…`, 17,195 B) or hidden 48 (M6 deep `ced993d2…`, 34,856 B; affine calibration `a=1.3, b=2.05` folded into `W2/b2`). Latency ~0.0024 ms/position (2.4 µs).
- 49 v2 features (`FEATURE_NAMES_V2`): `ply_norm`, `phase_opening`, `phase_middlegame`, `phase_endgame`, `phase_tactical`, `material_norm`, `white_to_move`, `in_check`, `total_pieces_norm`, `in_sf`, `sf_rank_inv`, `is_sf_top`, `sf_cp_norm`, `sf_has_cp`, `sf_mate_norm`, `sf_has_mate`, `sf_wdl_win`, `sf_wdl_draw`, `sf_wdl_loss`, `sf_pv_len_norm`, `sf_depth_norm`, `sf_cp_minus_top_norm`, `in_lc0`, `lc0_rank_inv`, `is_lc0_top`, `lc0_cp_norm`, `lc0_has_cp`, `lc0_q`, `lc0_q_minus_best_norm`, `lc0_wdl_win`, `lc0_wdl_draw`, `lc0_wdl_loss`, `lc0_visits_norm`, `lc0_cp_minus_sf_cp_norm`, `is_capture`, `is_check`, `is_castle`, `is_promotion`, `is_en_passant`, `capture_val_norm`, `moved_piece_val_norm`, `move_center_norm`, `syz_has`, `syz_wdl_norm`, `syz_dtz_norm`, `sf_top_gap_norm`, `engines_agree_top`, `lc0_available`, `candidate_count_norm`.
- Deployment history: M4 ranker `maxxen1.0.0.ranker` (`4c5e99a1…`) → default CPU-T1 profile; M6 deep ranker `maxxen1.0.0.deep_bt4.ranker` (`ced993d2…`) → GPU/CUDA Profile B (`config/maxxen_gpu.toml`); M7 dedicated SF-only rankers → no meaningful uplift, not promoted, ranker OFF in SF-only/Triumvirate profiles.

### 5.7 Config loader & Option B auto-thread profile

- Minimal TOML-lite parser (`src/config.cpp`); `${MAXXEN_HOME}` expansion; relative paths resolve against `MAXXEN_HOME`. C++ home resolution (`detectHome()` in `src/main.cpp`): env `MAXXEN_HOME` if set, else auto-detected from the executable path (`parent.parent_path()` when the exe is under `build/`, else the exe's parent directory), else `std::filesystem::current_path()`. (`scripts/run_sprt.py` separately defaults Python `MAXXEN_HOME` to `D:\MAXXENCHESS` on Windows or `/tmp/maxxen_home` elsewhere.) **UTF-8 without BOM** mandatory (a BOM breaks section parsing — PowerShell `Set-Content -Encoding UTF8` is a known pitfall; use LF/no-BOM tooling).
- `[engine]` auto keys (M8 Option B): `auto_thread_profile = false` (true in `maxxen_auto.toml`), `auto_8t_min_threads = 8`, `auto_sf_4t_threads = 4`, `auto_sf_8t_threads = 8`, `auto_sf_multipv = 1`.
- Budget resolution: CLI `--thread-budget N` (>0) > env `MAXXEN_THREAD_BUDGET` (valid >0) > `std::thread::hardware_concurrency()`; always ≥ 1.
- Policy when `auto_thread_profile=true`:
  - budget `< 8`: `stockfish.threads = min(auto_sf_4t_threads, max(1, budget))` (4→4T, 2→2T, 0→1T), `stockfish.multipv = auto_sf_multipv` (1), `triumviratus/lc0/ranker` off, `fusion.mode = "hybrid"`.
  - budget `>= 8`: `stockfish.threads = auto_sf_8t_threads` (8), `multipv = 1`, `triumviratus/lc0/ranker` off, `fusion.mode = "hybrid"`.
  - stderr: `[maxxen] auto_thread_profile budget=<B> branch=sf_only sf_threads=<T> mpv=1 tri=off mode=hybrid`.
- Helpers in `include/maxxen/config.hpp` / `src/config.cpp`: `resolveThreadBudget(cliBudget, envValue, hardwareThreads)` and `applyAutoThreadProfile(cfg, budget, summary)`; applied after load and on `ConfigFile` reload.
- **Caveat:** `run_sprt.py` dry-run prediction uses `os.cpu_count()` while C++ uses `hardware_concurrency()`; pass explicit `--thread-budget 4/8` for deterministic selection. The 8T branch is resource-asymmetric vs 4T opponents and must be disclosed separately.

### 5.8 SPRT harness (`scripts/run_sprt.py`)

- Wraps CuteChess CLI 1.5.1; generates temp `maxxen_a.toml` from a base/merge config; fixed `st` or `tc`; supports UHO-200 slices, `--log-all`, `--sf-only`/`--no-lc0-enabled`/`--no-ranker`, `--internal-sf-exe`/`--sf-eval-file`, `--matchup maxxen_vs_sf|maxxen_vs_lc0|maxxen_vs_lc0_cuda|maxxen_vs_tri|maxxen_vs_opp`, generic opponent flags `--opp-exe`, `--opp-name`, `--opp-file` (EvalFile), `--opp-sf-threads`, `--opp-sf-hash`, `--opp-sf-option KEY=VALUE`, `--opp-syzygy-dir`, internal Tri flags `--internal-tri-exe`, `--tri-threads`, `--tri-hash`, `--tri-multipv`, `--tri-move-overhead-ms`, `--tri-eval-file`, and `--thread-budget N` (Option B).
- Reproduces CuteChess 1.5.1 BayesElo SPRT LLR (`+0.5` Jeffreys/Dirichlet prior; `elo0=0, elo1=10, alpha=beta=0.05` → bounds **±2.944**); verified by `tests/test_run_sprt_llr.py`.
- Records disclosure metadata (`opponent_kind`, `opponent_exe_sha256`, `opponent_name`, internal engine SHAs, fusion/engine/auto settings, `thread_budget_resolved`, `auto_branch_expected`, `auto_runtime_summary_expected`) and archives PGN/report/log/hybrid JSONL to `H:`.

### 5.9 Fetch / update scripts

- `scripts/fetch_stockfish_dev.py`: `# BEGIN AUTO-PIN` block (managed by updater) → downloads official `stockfish-windows-x86-64-universal.zip` or `stockfish-linux-x86-64-universal.tar.gz`, verifies archive SHA-256, safely extracts member, verifies binary SHA-256, installs to `engines/stockfish-dev/stockfish[.exe]` (chmod +x on Linux), probes UCI `id name Stockfish dev-20261229-8af363cd`; **refuses to touch `engines/stockfish-19/`**. Flags: `--archive`, `--dest`, `--platform {auto,windows,linux}`, `--force`, `--help`.
- `scripts/update_stockfish_dev.py`: queries `official-stockfish/Stockfish` releases API, selects newest non-draft release with both universal assets, verifies archive + extracted binary SHA-256 (including GitHub asset digest when present), probes Linux UCI identity, updates `fetch_stockfish_dev.py` AUTO-PIN block and `config/stockfish_dev.lock.json`; `--check` / `--dry-run` modes.
- `scripts/fetch_triumviratus.py`: pinned `Tors3/Triumviratus` v9.0 assets (Windows universal `00c46e5d…`; Linux auto-selected by `/proc/cpuinfo`: `avx512f+bw+vl+dq` → `avx512` `a0266b06…`; `avx2+bmi2` → `avx2` `5eabe7a5…`; `avx2` → `avx2-nopext` `8619b163…`; else `sse41` `f0d12714…`); SHA-256 + UCI (`id name Triumviratus - 9.0`) verified; installs `engines/triumviratus/`; refuses to touch Stockfish directories. Embedded net `nn-lex-hortensia.nnue` (205,649,601 B, SHA `5a33b378…`); bench 172,532.
- `scripts/download_syzygy.py`: fetches 3-4-5 WDL/DTZ with official SHA-256 manifest verification; `scripts/sync_syzygy_lake.py`: syncs all 290 files to `H:` with manifest.

### 5.10 Data lake (`H:\MAXXENCHESS\`) & manifests

- Top-level layout: `manifests/`, `schemas/`, `raw/{engines,books,pgns,tools,config,syzygy}/`, `labeled/{sf19_evals,lc0_evals,oracle_q}/`, `disagreements/`, `games/`, `sprt/{m0,m1,m2,m4,m5,m6,m7,m8}/`, `models/{checkpoints,releases}/`.
- `scripts/lake_sync.py`: copies complete shards locally staged on `D:` to `H:`, re-hashes the remote copy (FUSE-rclone integrity), writes a manifest JSON (`manifest_v1` schema: `dataset_id`, `tier`, `schema_version`, `record_count`, `shards[]` with file/bytes/sha256, etc.) in `H:\MAXXENCHESS\manifests\`; `--verify-manifest` re-verifies.
- **Dynamic count:** 1,121 verified manifests as of 2026-12-30 (1,086 at M7 final; 170 at M6 end; 110 at M5 end). Workstream prefixes observed in the final inventory include `sprt-m5*` (39), `sprt-m7-cpu-sf-only*` (38), `sprt-m7-cpu-sfdev-*` v12/v12 pure (33), `sprt-m7-cpu-sfdev-v13*` (77), `-v14*` (97), `-v15*` (97), `-v16*` (97), `sprt-m7-local-sfdev*` (213), `sprt-m8-cpu-tri-pilot*` (28), plus ranker/model/config/docs manifests. Treat the total as workspace-dependent.
- MinIO/HF Storage: `H:` is an HF Storage FUSE-rclone volume (6.5 TB quota user-confirmed; Windows logical-disk size probe shows placeholder ~1 PiB).

---

## 6. Engines, Profiles, Configs & Models Matrix

### 6.1 Config profiles (`config/*.toml`)

| Config | SHA-256 (full) | Mode | Internal engines | Ranker | Syzygy | Role |
|---|---|---|---|---|---|---|
| `config/maxxen.toml` (protected) | `a4fec30b744038a653bcc8ff926d6905a28d3ce433c7ea00d3ce769a272c7db2` | `hybrid` | SF19 4T/512 MPV5 + Lc0 `--backend=onnx-cpu` T1 2T/MPV3/minibatch 1 (ready 120 s, grace 8 s) | M4 `4c5e99a1…` w=0.25, thr=0.25 | 5-pc `bench/syzygy` | M4 CPU default hybrid (untouched baseline) |
| `config/maxxen_gpu.toml` (protected) | `52f9af1abf031ec211055624011824706b445cdcd430796e21d4f49f4559b208` | `hybrid` | SF19 4T/512 MPV5 + Lc0 `--backend=cuda-fp16` BT4 2T/MPV3/minibatch 16 (ready 240 s, grace 25 s) | deep `ced993d2…` w=0.25, thr=0.25 | 5-pc | M6 Profile B GPU/CUDA backend-conditional |
| `config/maxxen_sf.toml` (protected) | `1326e0719e1fdb1d0e548fb8b1c5a72756e995aa958d53a810b1f78d9d6baea3` | `hybrid` (Lc0 disabled) | SF19 4T/512 MPV3 MO30, `syzygy_probe_depth=1`, `50move_rule=1` | deep `ced993d2…` enabled w=0.25 | 5-pc | M7 SF19-only control baseline |
| `config/maxxen_sf_dev.toml` (protected) | `1b622ea6f4cb5247c3a51059a8c54c1519fa99a852c17c9f7132bf1ba97c4969` | `hybrid` (Lc0 disabled) | SF dev `dev-20261229-8af363cd` 4T/512 MPV1 MO30, `syzygy_probe_depth=1`, `50move_rule=1` | disabled w=0.0 | 5-pc | **M7 final SF-only release profile** (source of 352 g result vs SF19) |
| `config/maxxen_triumvirate.toml` | `d5597f7e8c249f9507dab92e20e814c62d546629525f6dd60a26907cd46df832` | `triumvirate` | SF dev 2T/512 MPV2 + Triumviratus 9.0 2T/512 MPV2 (MO30, ready 60 s, grace 2 s), Lc0 off | disabled w=0.0; `tri_ranker_compat=false` | 5-pc | **M8 optional Triumvirate fusion** (pilot provisional negative/neutral) |
| `config/maxxen_auto.toml` | `b74c34a5e9a12a641361d21bcba04116f60754f652062f46a3e4bdff34a275f3` | `hybrid` (auto SF-only) | SF dev base 4T/512 MPV1 MO30 + auto keys (`auto_thread_profile=true`, `8`, `4`, `8`, `1`); Tri/Lc0 disabled | disabled w=0.0 | 5-pc | **M8 Option B default auto profile**: budget <8 → SF `min(4,budget)`T; ≥8 → SF 8T; MPV1; tri/lc0/ranker off |
| `config/maxxen.toml.template` | `fa8faa2aac92e9775a4e8891a775f670d0c94233a3c7479c8166c60906910686` | `hybrid` | Copy of M4 default template for host edits | M4 w=0.25 | 5-pc | Template |

Protected defaults that **must remain unchanged** unless explicitly re-locked/audited: `maxxen.toml` (`A4FEC30B…`), `maxxen_gpu.toml` (`52F9AF1A…`), `maxxen_sf.toml` (`1326E071…`), `maxxen_sf_dev.toml` (`1B622EA6…`), `config/baselines.lock` (`ACE8C5EE…`), `models/maxxen1.0.0.ranker` (`4C5E99A1…`), `models/maxxen1.0.0.deep_bt4.ranker` (`CED993D2…`).

Additional config files: `config/baselines.lock` (11,356 B, SHA `ace8c5eeb5135e9b7fa9c51c69b7b28b6ace506eb05dc6f05d132d824de05e64`), `config/stockfish_dev.lock.json` (1,052 B, SHA `52a510e6d9c10ffe94d7e40ca6403137217341525b41c62da231715dfe02dcfb`).

### 6.2 Models & rankers

| Model | Bytes | SHA-256 | Schema / dims | Status |
|---|---:|---|---|---|
| `models/maxxen1.0.0.ranker` | 17,195 | `4c5e99a1d85f727689413c072636bcb34a866321f91328c560f8821c6710fc5d` | `MAXXENRANKER 2`, 49 feat, hidden 24, cal folded | Protected M4 CPU-T1 default (`maxxen.toml`) |
| `models/maxxen1.0.0.deep_bt4.ranker` | 34,856 | `ced993d269d1ddb17a183db79316998cb7c9a3f47e556696397667e45ef91800` | `MAXXENRANKER 2`, 49 feat, hidden 48, affine cal a=1.3 b=2.05 | Protected M6 deep-BT4 GPU profile (`maxxen_gpu.toml`) |
| `models/maxxen1.0.0.m3_v1_archive.ranker` | 11,785 | `e33c8fc04afc39c394fb25002a64ce4850fba2295da77a6664ef75e0e6bfd03e` | `MAXXENRANKER 1` (28 feat, hidden 32) | Archived M3 baseline only |
| Candidate rankers (`models/candidates/`, gitignored) | — | e.g. M7 `mp1_sf2_lc2_h48_wd02_mse30_lr005_ep150_s123_raw.ranker` `6cf7397b…` | `MAXXENRANKER 2` | Evaluated, not promoted (SF-only ranker negative) |

Ranker `.ranker` binaries are gitignored and archived on `H:` (`models/releases/`, manifests).

### 6.3 Engine & asset pins

| Component | Pin | Bytes | SHA-256 |
|---|---|---:|---|
| Stockfish 19 (Windows) | `sf_19`, commit `edb0d9db6731067ec50ce619ff372b463bc4dd5d`, `id name Stockfish 19` | 103,046,300 | `45bc8e4969147db9c2eb533810637994619bff0eacc81ccfd9854394901bcbd0` |
| SF19 NNUE | `nn-1a298aa575a0.nnue`, SFNNv16 `(86896,1024,32,32,1)` | 98,511,183 | `1a298aa575a085434d29027978dc36867fe9c5bcea9376654b7a8eba1e52dfc2` |
| Stockfish dev (current pin) | `stockfish-dev-20261229-8af363cd`, published 2026-12-29T17:45:24Z, `id name Stockfish dev-20261229-8af363cd`, embedded `nn-36f9fbc7c134.nnue` | win zip 101,204,878; linux tar 101,154,259; win exe 145,236,636; linux exe 145,208,592 | zip `f54186860c57a50cd9d80dd975185eebaf0d153e2aafe6fbfc7c1b57461c7195`; tar `0b2b3c7bb28414ed1ff662e2175b36a06e145dfb9c71119dd281ad8eb72bb406`; win exe `fd752b941da0bce87eb580b8b35ff412706e869c360e19ea9228e61655bb4a99`; linux exe `873e5e9e483132cba958b79f098acee315cb85eec5183ea537dcf056b428812c` |
| Lc0 (primary CUDA baseline) | commit `fbe586b620f4658bbfafb65fc707fb15320125ff` (2026-12-28T02:33:26Z), built from source on Kaggle; official RC ref `v0.33.0-rc0` (`9f45ea44…`), stable `v0.32.1` (`fd71a2d9…`) | — | built on Kaggle: 13,157,112 B `f685a69a104a2338a47faed2242edf8dc8acacd51409d7335bfccdd5cd02c6b9` (M6) |
| Lc0 BT4 net | `BT4-1024x15x32h-swa-6147500-policytune-332.pb.gz` | 382,645,315 | `e6ada9d6c4a769bfab3aa0848d82caeb809aa45f83e6c605fc58a31d21bdd618` |
| Lc0 local smoke | `engines/lc0/onnx-dml/lc0.exe` (v0.33.0-rc0, `--backend=onnx-cpu`) + T1 net `t1-256x10-distilled-swa-2432500.pb.gz` 37,118,673 B | 1,740,288 | exe `c074d3acf77f1f38da204984df869c2eda426670141bf3779c59d86c398b60e4`; T1 net `bc27a6cae8ad36f2b9a80a6ad9dabb0d6fda25b1e7f481a79bc359e14f563406` |
| Triumviratus 9.0 (Windows) | `Tors3/Triumviratus` v9.0, `id name Triumviratus - 9.0`, bench 172,532 | 208,986,624 | `00c46e5d333acbafbe5bddfbfaa4cb2fe813f08c90b1f9ad5df25f4fd9669013` |
| Triumviratus 9.0 (Linux) | `avx512` / `avx2` (Kaggle Xeon) / `avx2-nopext` / `sse41` | 208,893,776 / 208,876,352 / 208,864,064 / 208,753,776 | `a0266b06ef35860182f0261e7f763afe592f834c80eacedb54e8849482d94f42` / `5eabe7a54494c22eb14462513a41991279220283dea693851621f753cb435e4b` / `8619b163fd809bf003dc27dc0c4d980cc51ae8ca4f1e799dc642b18c7b3eb053` / `f0d1271411cf77a0900c2fbcc6cc5bda70ccbb73a02e5cf634f063a72e7690ff` |
| Triumviratus embedded net | `nn-lex-hortensia.nnue` | 205,649,601 | `5a33b3786b608819434cd8fc500054e94effa78509eb69ba0a9c089740a9590c` |
| Opening book | `UHO_Lichess_4852_v1.epd` (2,632,036 positions) | 174,889,110 | `7a7f6470615a69c6cf23d565417701d38732876f480af90d67b42abade35644a` |
| UHO-200 slice (repo) | `bench/books/uho_200.epd` (200 lines, LF) | — | `18e0fd867dcc34d27bc32a90e865dae25f940f545fbb51e7a76436348a870732` (seed-20261230 shuffle `b296d5cc6d99b815d4441d8c05f0f8bcfa32579dd1408253646d3ba1b5ecf705`) |
| Match harness | CuteChess CLI 1.5.1 | 946,176 | `8889f9582dc688c567704cf083f6025baf77f791cde903698c70b3420caf5d7e` |
| Syzygy 3-4-5 | 290 files (145 WDL + 145 DTZ) | 983,957,920 | manifest `21a31e2aee9b01646c0c19cd0f426aea948ab8e20638d7190d99a4e9d0d7f42c` |
| Vendored chess.hpp | `Disservin/chess-library` commit `19b1ba5988df79135383892bd9c5131a7d2ce7b8`, MIT | — | `8fe32a50b9a4ceab155ed357230679067d9331867dc433b126631f3360b20a26` |
| Vendored Fathom | `jdart1/Fathom` commit `c9c6fef0dddc05d2e242c183acf5833149ab676d`, MIT | — | `tbprobe.c` `8874ea804b249454de43e4d837cbf76531ed962cdc9682efed04f09513070600` |

---

## 7. Verified Results & Exact Numbers

> **Read this first:** only game results from paired CuteChess SPRT runs with verified W/D/L + LLR + scope are strength evidence. Offline **oracle regret** and **live-decision policy sweeps** are **proxy metrics** on labeled positions, not Elo. Individual 8-game jobs are noisy (Elo CI ±~200); only pooled results carry weight.

### 7.1 M7 — SPRT bound crossing (SPRT; the only crossing in the project)

**Profile:** internal official **Stockfish `dev-20261229-8af363cd`** wrapped in SF-only MAXXEN (`config/maxxen_sf_dev.toml`: 4T/512 MB, MultiPV 1, Move Overhead 30 ms, ranker OFF, Syzygy OFF) vs opponent official **Stockfish 19** (4T/512 MB, MultiPV 1, no Syzygy). CuteChess 1.5.1, `st=1.0 s/move`, `timemargin=20000`, `concurrency=1`, UHO-200 shuffled seed `20261229`, 8 games/job, Kaggle CPU 4 vCPU (Xeon 2.20 GHz, `enable_gpu=false`), SPRT `elo0=0, elo1=10, alpha=beta=0.05` → bounds **±2.944**.

| Pool | Games | W/D/L | Score | Elo est [95% CI] | CuteChess BayesElo LLR | Decision |
|---|---:|---:|---:|---|---:|---|
| v13 main (s0..s28) | 64 | 21/36/7 | 60.94% | +77.25 [+22.48, +136.12] | +0.9370 | inside |
| v14 main (s32..s76) | 96 | 37/37/22 | 57.81% | +54.74 [+0.61, +111.65] | +0.6480 | inside |
| v15 main (s80..s124) | 96 | 35/41/20 | 57.81% | +54.74 [+2.54, +109.52] | +0.6974 | inside |
| v16 main (s128..s172) | 96 | 32/52/12 | 60.42% | +73.46 [+27.43, +122.19] | +1.2565 | inside |
| v13+v14 main | 160 | 58/73/29 | 59.06% | +63.68 [+24.41, +104.63] | +1.4629 | inside |
| v13..v15 main | 256 | 93/114/49 | 58.59% | +60.31 [+28.88, +92.76] | +2.1562 | inside |
| **v13..v16 main (final)** | **352** | **125/166/61** | **59.09%** | **+63.88 [+37.74, +90.76]** | **+3.3415** | **CROSSED +2.944 (H1 accepted)** |
| v12 pure + v13..v16 main (s0 repeated) | 360 | 127/170/63 | 58.89% | +62.43 [+36.58, +88.98] | +3.3330 | crossed |
| v12 all dev + v13..v16 main (s0 repeated) | 368 | 130/173/65 | 58.83% | +62.02 [+36.40, +88.32] | +3.3665 | crossed |
| v13..v16 wrapper control (SF19 vs SF19) | 112 | 30/57/25 | 52.23% | +15.52 [−29.76, +61.34] | +0.1970 | calibrated / inside |
| v12..v16 wrapper control (SF19 vs SF19) | 120 | 31/60/29 | **50.83%** | +5.79 [−38.49, +50.27] | +0.0144 | ~50%, no inflation |
| v12..v16 whole-machine dev (opp SF19 2T/128 MB) | 32 | 10/17/5 | 57.81% | +54.74 [−27.30, +143.45] | +0.2824 | directional only |

- **Crossing sequence:** after v16 k3 (328 g) pooled LLR reached **+3.0441 ≥ +2.944** (119W/150D/59L, 59.15%, +64.28 [+36.82, +92.56]); pre-registered stop rule triggered (no v17; spare slices s176..s196 unused). The final v16 k1 job (32 g, 94m31s) completed cleanly and strengthened the final 352 g pool to **+3.3415**. Coverage: 44 slices s0..s172 = 176 distinct UHO-200 openings, 0 FEN overlaps.
- **Population:** 16 kernels / 60 jobs total — v13 (4 kernels / 12 jobs / 96 g: 2 dev + 1 control per kernel; 2 wrapper-control + 2 whole-machine jobs), v14–v16 (4 kernels / 16 jobs / 128 g each: 3 dev + 1 wrapper); 0 warnings/forfeits/illegal moves.
- **Artifacts:** `v16_sfdev_pooled_summary.json` 27,087 B SHA `ebe7f130493e5123d1ec911778b35cfcd6f3142db828ce610ccb10007e81b702` (H manifest `sprt-m7-cpu-sfdev-v16-pooled`); v14 12,948 B `612d82c7…`; v15 22,464 B `1c50d965…`; per-kernel manifests `sprt-m7-cpu-sfdev-v{13..16}-k{0..3}-{acc1,acc2}-v1`.
- **Precursor controls (inside ±2.944, negative/neutral):** v11 SF19-only wrapper (6 Kaggle jobs/48 g): equal-resource 4 jobs/32 g = 6W/11D/15L (35.94%); whole-machine 2 jobs/16 g = 3W/6D/7L (37.5%); all six jobs between −136.97 and −88.74 Elo. v12 (5 jobs/40 g, slice0): `dev eq4t512` 2/4/2 (LLR −0.0075); `dev MPV3+mp1raw` 3/3/2 (+43.66, LLR +0.0397); `SF19 wrapper control` 1/3/4 (−136.97, LLR −0.1548); `wholemachine dev` 3/4/1 (+88.74, +0.1080); `wholemachine dev MPV3+ranker` 4/3/1 (+136.97, +0.1417).

### 7.2 M7 — Local 5-piece Syzygy arm & profile selection (SPRT; directional)

- **Local paired 40 g comparison (s0..s16, Maxxen-only 5-piece Syzygy vs SF19 no-Syzygy, `st=1.0`):**
  - **Arm A — dev MPV1 + Syzygy, ranker OFF:** 14W/21D/5L (61.25%), +79.53 Elo [+7.14, +159.55], LLR +0.5439 (3,446 recs; ranker 0; `syz_used` 402; 0 non-top-1 overrides).
  - **Arm B — dev MPV3 + `mp1raw` w=0.30 + Syzygy:** 14W/14D/12L (52.50%), +17.39 Elo [−71.36, +108.51], LLR +0.0622 (3,835 recs; fusion `ranker_used` 3,001/3,835 = 78.25%; `syz_used` 834 = 21.75%; 338 non-top-1 overrides). `mp1raw` is OOD without Lc0 features.
  - Paired A−B over 40 opening-color pairs: mean +0.0875, SE 0.0534, CI95 [−0.0171, +0.1921]; A better on 13 pairs, B on 6, 21 tied. Selection: **Profile A** (cleanest/directionally strongest).
- **Final local arm 160 g (s0..s76, 20 jobs, 80 distinct openings, 0 overlaps):** internal SF dev-20261229 4T/512 MPV1 MO30 + 5-piece Syzygy (Maxxen-only) vs SF19 4T/512 MPV1 no-Syzygy: **50W/77D/33L (55.31%), +37.05 Elo CI95 [−1.56, +76.60], LLR +0.8238**. Inside ±2.944 and CI includes 0 → **directional only**. Hybrid logs: 14,312 recs, 0 schema errors, `syzygy_used` 2,331 (16.3%), `ranker_used` 0, 0 Lc0 candidates, all `w_sf=1.00 w_lc0=0.00`. Summary `local_sfdev_mpv1_syz_pooled_summary_160g.json` 176,389 B SHA `2276be831ee3d0d1913d13d5e6850c5829e190ec2dd9e33ab0b74578e0b6f806` (H manifest `sprt-m7-local-sfdev-mpv1-syz-pooled-160g`). Separate arm from the Kaggle 352 g pool — not pooled together.
- **SF-only ranker negative result:** dedicated SF-only training (13 H manifests; `models/candidates/sf_only_report.json` 1,673,365 B SHA `8c7458cab7b25cafcee0a0651422d952f05dabaa35ecc53eee9e6e0ef0654441`) showed no meaningful uplift over pure SF top-1 + Syzygy across `sf5_only`/`sf3_only`/`sf2_only` regimes: robust winners had |Δ test_all| ≤ 15e-6 with paired CIs spanning 0; val-#1 rows overfit/degraded old sets. Not promoted → **ranker OFF** in `maxxen_sf_dev.toml`/`maxxen_auto.toml`.

### 7.3 M6 — GPU SPRT v4 (SPRT; inconclusive, functional PASS)

Kaggle Tesla T4 (`cuda-fp16`, BT4 net `e6ada9d6…`, deep ranker `ced993d2…` w=0.25, `st=1.0`, UHO-200, `concurrency=1`, no Syzygy on Kaggle), repo commit `1956722`:

| Match | Games | W/D/L | Score | Elo est [95% CI] | LLR | Decision |
|---|---:|---:|---:|---|---:|---|
| Maxxen hybrid (SF19 2T/128 MPV5 + internal Lc0 BT4 `cuda-fp16` 2T/MPV3/minibatch 16) vs Lc0CUDA BT4 2T/minibatch 16/MPV1 | 16 | 6/8/2 | 62.5% | +88.74 [−29.51, +232.65] | +0.226 | Inconclusive; functional PASS |
| Maxxen hybrid vs SF19 2T/128 MPV1 | 8 | 1/5/2 | 43.75% | −43.66 | −0.0795 | Inconclusive; functional PASS |
| Ranker ablation (`ced` w=0.25 vs no-ranker) | 4 | 1/3/0 | 62.5% | +88.74 | +0.0818 | Inconclusive; functional PASS |

- **Minibatch probe (1,000 ms startpos T4):** `MinibatchSize=1` → 112 visits/depth 5; `16` and `0` (auto) → 207 visits/depth 6 (+84.8%) → deployed `minibatch_size=16`.
- 0 forfeits/crashes/illegal moves across all 28 g; logs schema PASS; `ranker_used` 80.9% / 79.2% / 66.9% / 0%; Lc0 visits median 590–648, p90 1,204–12,041. **All LLRs inside ±2.944 → no strength/parent-beating claim.**

### 7.4 M5/M6 — Offline oracle regret & tuning (PROXY — not Elo)

- **M5 val-only tuning (`stage/m5_tuning/m5_tuning_report.json`, 2,225,844 B):** deployed defaults `weight_ranker=0.25`, `confidence_fallback_threshold=0.25` sit on the val-optimal plateau on all datasets; no TOML change. Combined val (n=391): blended **0.001060** vs L2 0.001332, SF top-1 0.001660, pure 0.001792. Combined test (n=587): blended **0.003380** vs pure 0.003733, SF top-1 0.003750, L2 0.005635. seed1000 test (n=92): blended **0.004929** vs SF/pure 0.005353 vs L2 0.008413. Phase-weight/tactical sweeps kept defaults.
- **M6 deep-BT4 ranker `ced993d2…` (hidden 48, affine cal 1.3/2.05, trained on deep combined train/val only):**

| Dataset (oracle regret, lower = better) | M4 `4c5e99a1…` | `ced993d2…` deep ranker | Baselines |
|---|---:|---:|---|
| Deep combined val (blend/pure) | 0.000857 / 0.002188 | **0.000528 / 0.001409** | — |
| Deep combined test n=587 (blend/pure) | 0.003858 / 0.003904 | **0.002358 / 0.002643** (opt-tie 0.9284, blend used 292) | SF top-1 0.003759; deep L2 0.003210 |
| Deep m4run01 test n=495 (blend/pure) | 0.003568 / 0.003634 | **0.002407 / 0.002526** | — |
| Deep seed1000 test n=92 (blend/pure) | 0.005418 / 0.005353 | **0.002092 / 0.003272** | — |
| Round-2 unseen deep test n=481 | — | **0.001015 / 0.000878** | SF 0.001146; L2 0.001517 |
| All-3 combined deep test n=1068 | 0.002497 / 0.002690 | **0.001753 / 0.001848** | — |
| T1 CPU combined test (regression caveat) | 0.003380 / 0.003733 | 0.004606 / 0.004294 | — |

- **Deep labeling quality:** single-context `cuda-fp16` Lc0 1,000 ms/move, 2T, MultiPV 3, minibatch 16 → medians 315 / 305 / 337 visits, depth ≥5 in 55.7% / 58.2% / 54.96% (vs shallow M5 BT4 median 3 visits, depth ≥5 0%; T1 median 1 visit). Still bounded (~300 visits, depth 4–7), not full-strength LTC.
- **Cross-domain:** deep ranker regresses local T1 CPU/shallow BT4 features → promoted as **GPU/CUDA-only Profile B** (`config/maxxen_gpu.toml`); default CPU `config/maxxen.toml` + M4 ranker untouched. 18 round-2 retrain candidates did not beat `ced993d2…` (`models/candidates/m6_round2_report.json`, SHA `b15a8e72…`).
- **Later GPU hybrid attempts (M7 prior to pivot, insufficient):** single-GPU v6 best p10 vs SF19 4T/256: 2W/4D/2L (LLR −0.00748); 2×T4 multiplexing `v7a_v2` best `p22_mux` 2W/3D/3L (LLR −0.0522), all jobs LLR in [−0.295, −0.052] — no crossing. SF19 baseline alone beat capped Lc0CUDA BT4 at 1 s/move 5W/5D/0L (+190.85 Elo), showing 1 s/move T4 Lc0 is not full-strength Leela.

### 7.5 M8 — Triumviratus integration & pilot (SPRT; provisional, 8 games/arm)

Profile tested: Maxxen Triumvirate = official SF dev-20261229 2T/512 MB MPV2 + official Triumviratus 9.0 2T/512 MB MPV2 (4T/1024 MB total; Lc0 off; old Lc0-trained ranker off; Syzygy off on Kaggle), seed `20261230`, `st=1.0`, Kaggle 4 vCPU, commit `5bced61`.

| Arm | Matchup | W/D/L | Score | Elo est [95% CI] | LLR | Records / top-1 agree |
|---|---|---:|---:|---|---:|---|
| a1 | MAXXEN-Triumvirate 2T+2T MPV2 vs SF dev 4T/512 MPV1 | 0/4/4 | 25.0% | −190.85 [−463.74, −45.28] | −0.3247 | 608 / 71.05% |
| a2 | MAXXEN-Triumvirate 2T+2T MPV2 vs Triumviratus 9.0 4T/512 MPV1 | 2/2/4 | 37.5% | −88.74 [−455.10, +132.64] | −0.0849 | 691 / 70.91% |
| a3 | SF-dev-only 4T/512 MPV1 vs Triumviratus 9.0 4T/512 MPV1 | 3/4/1 | 62.5% | +88.74 [−85.04, +330.23] | +0.1080 | 715 / n/a (SF top) |
| a4 | Wrapper control SF dev 4T vs SF dev 4T | 2/5/1 | 56.25% | +43.66 [−114.88, +224.51] | +0.0605 | 705 / n/a (SF top) |

- Pooled pilot (`m8_tri_pilot_pooled_summary.json`, 4,147 B, SHA `a9addd8cccb52451ad08361982e78edf56976021780322a7886d0c4f0ff7b683`): primary combo a1+a2 16 g = 2W/6D/8L, LLR **−0.3162**; all-dev 24 g = 5W/10D/9L, LLR **−0.2182**; 4 disjoint slices (16 openings, 0 overlaps). **Honest read: operationally clean (0 warnings/forfeits; Tri avx2 UCI + bench 172,532 exact; 0 Lc0 non-null; Tri candidate fields populated in a1 608/608 and a2 691/691; a3/a4 are SF-only hybrid (`in_tri=false`, `tri_available=false`, 0 non-null Tri candidates; 715/715 and 705/705 chosen SF top-1)) but scientifically provisional negative/neutral — splitting 4 vCPU into 2T SF + 2T Tri is search-starved vs a single 4T engine. No strength claim over latest SF dev or Tri 9.0.**
- **Local 4-game slice0 exploratory jobs (tuner-verified, commit `5bced61`, not evidence):** job1 default 2T+2T vs SFdev 2/0/2 (LLR −0.0025); job2 vs Tri9 1/1/2 (−0.0433); job3 SFdev-only 4T vs Tri9 0/4/0 (−0.0125); job4 MPV3 1/2/1 (−0.0042); job5 max-power 8T (4T+4T) vs SFdev 1/2/1 (−0.0042); job6 `use_tri_wdl` 0/3/1 (−0.0955). 0 schema errors; parity max fused diff ≈5e-7; `use_tri_wdl=true` logged `tri_score` matches simulator exactly (diff 0.0).
- **Color-split synthesis (`m8_color_and_pilot_synthesis.json` 24,407 B SHA `1aef4c48…`):** combined equal-resource 2T+2T default (local job1/2 + Kaggle a1/a2, 24 g): 5W/7D/12L (.3542); **White 5W/7D/0L (.7083), Black 0W/0D/12L (.000)**. vs SFdev 12 g: 2/4/6 (White 2/4/0, Black 0/0/6). vs Tri9 12 g: 3/3/6 (White 3/3/0, Black 0/0/6). By contrast SF-dev-only 4T vs Tri9 (local job3 + Kaggle a3, 12 g): 3W/8D/1L (.5833; White 3/3/0, Black 0/5/1 .4167). Descriptive only, small n, local slice0 shares openings 183/168 with Kaggle a1's first two openings.
- **Offline fusion scan (proxy, 136 captured positions 2T+2T MPV5, 1 s/move):** top-1 agreement **103/136 (75.7%)**, disagreements 33; classes opening 62 / tactical 29 / middlegame 37 / endgame 8; disagreements: opening 12/62 (19.4%), tactical 1/29 (3.4%), middlegame 15/37 (40.5%), endgame 5/8 (62.5%); SF top-1 in Tri top-3 130/136, top-5 133/136; shared moves 541, cp diff mean −1.38 / median −1.0 / stdev 28.80; MPV1 default on the 33 disagreement positions: 33/0/0 SF-top/Tri-top/other (all 33 choose SF top-1; total 103 agree + 33 SF-top). Parity: smoke 173 records 0 mismatches max \|fused diff\| 4.99854e-7 (`tri_parity_smoke.json`); offline 136 captures 136/136 identical choices across MPV5/3/2/1 and modes (`tri_offline_crosscheck.json` 25,370 B SHA `a7265240…`).
- **Live policy sweeps (proxy, local jobs 1–2, 4–5: 16 variants; job 6: 17 variants with `use_tri_wdl_off`):** agreement bonus 0/0.03/0.05 changes 0–1 moves (<0.3%); weight tweaks 0–9 moves (≤2.7%); `missing_penalty=0` 0–6 moves (≤1.8%); `use_tri_wdl` toggle 4–13 moves (1.2–3.6%); SF-only differs 32–61 (9.6–16.8%); Tri-only differs 48–92 (14.5–23.6%); MPV1 differs 34–63 (10.2–16.2%). Proxy drops are within-engine and MPV-width dependent; no sweep metric proves outcome — live SPRT is the decider.
- **Deterministic parity across 5,063 logged decisions** — local jobs 1–6 (2,035 records), Kaggle pilot a1–a4 (2,719 records), smoke (173), offline (136) — 0 chosen/phase mismatches, max \|fused diff\| ≈5e-7 (6-decimal log rounding).

### 7.6 Option B verification (functional, local)

- `maxxen_config_uci_tests` → `CONFIG_UCI_UNIT_TESTS_PASS checks=200`; fusion/ranker/Syzygy PASS; `maxxen_supervisor_tests` → `SUPERVISOR_TRI_TESTS_PASS`; `test_m4_end_to_end.py --skip-match` PASS (parity 80 recs/443 cands `max_abs_diff=4.985e-12`); `test_run_sprt_config.py` / `test_run_sprt_llr.py` PASS.
- Live UCI smoke: `--thread-budget 4` → `sf_threads=4`; `8` → `8`; `2` → `2`; `MAXXEN_THREAD_BUDGET=4` → `4`; env 4 + CLI 8 → CLI wins `8`; no CLI/env on 12T host → `budget=12 sf_threads=8`; non-auto `maxxen_triumvirate.toml --thread-budget 4` → no auto line. All auto cases: SF-only hybrid, `w_sf=1.00 w_lc0=0.00 ranker=0`, Stockfish child only, no Tri/Lc0 `w_tri`.
- Independent verification (`stage/m5_tuning/auto_optionb_verify.json`, 9,171 B, SHA `a59ff5a938557ebde8f6c6d524b4ec7696a899103518fca1d876de893e60c3b0`, H manifest `ranker-m8-auto-optionb-verify`; binary `bcca6b7f…`): UCI startup exact stderr for CLI 4→`sf_threads=4`, 8→`8`, 2→`2`, 12→`8` cap, env 4→`4`, env 4 + CLI 8→`8`, default 12T→`8`, non-auto Tri config CLI 4→no auto line; `run_sprt.py --dry-run` budgets 4/8/2 → `auto_branch_expected=sf_only`, exact expected strings, Maxxen args `--thread-budget N`, syzygy `""` preserved; local `bench/syzygy` 291 files / 984,002,463 B valid (KQvK probe WDL 2, DTZ 3).
- Optional 2-game CuteChess smoke (`maxxen_auto.toml --thread-budget 4` vs SF dev 4T/512 MPV1, st=0.05, 16.12 s): 2/2 games 1W/1D/0L — functional only, not a strength result. `run_sprt.py --dry-run` verified `auto_branch_expected="sf_only"`, exact expected summary strings, Maxxen args `--thread-budget N`.

---

## 8. Why Beating Latest Stockfish at Equal Resources Is Unrealistic Today

1. **MAXXEN is an orchestrator/wrapper, not a new top-tier search or evaluation algorithm.** In SF-latest-only profiles with MPV1, no ranker, and no Syzygy, fusion collapses to Stockfish's top-1 move (`merged=1`, `src=stockfish`, `w_sf=1.00 w_lc0=0.00`). Against the same Stockfish binary at equal 4T/512 MB MPV1, expected score is ~50%; wrapper controls confirm it (120 g: 50.83%, LLR +0.0144; 112 g: 52.23%, LLR +0.1970; M8 a4 8 g: 2W/5D/1L, LLR +0.0605).
2. **M7's +63.88 Elo came from a newer Stockfish build, not fusion magic.** Internal `dev-20261229-8af363cd` is newer than pinned Stockfish 19 and ships the newer embedded NNUE (`nn-36f9fbc7c134.nnue`, which SF19 cannot load — exit rc=1 on search). The SPRT crossing is real for that disclosed version comparison, but it does not demonstrate same-version fusion uplift.
3. **Multi-engine fusion has real resource costs.** On 4 vCPU, splitting into 2T SF + 2T Tri 9.0 halves each engine's threads while the opponent runs 4T MPV1; M8 pilot a1 (0W/4D/4L) and a2 (2W/2D/4L) show the split is provisionally negative/neutral, with a severe White/Black split. Even with SF19 internal at MPV3/MPV5 (v11 wrapper tests), extra MultiPV widths weakened search vs opponent MPV1.
4. **Fusion only helps if the second engine knows something Stockfish misses.** Offline M8 scan shows 75.7% top-1 agreement; disagreements concentrate in middlegame (40.5%) and endgame (62.5%) but only 3.4% in tactical positions; SF and Tri cp scales are comparable (shared-move diff mean −1.38 cp). Without a demonstrated independent edge, fusion can hurt as easily as help.
5. **Frontier engines are close to the practical ceiling.** Frontier releases often trade +5–20 Elo. “High-difficulty / +300–500 Elo” gaps are not promised and would require SPRT `LLR ≥ +2.944` on a fixed, fair, resource-equal profile. Capped 1 s/move T4 Lc0 (M6) or 4 vCPU CPU matches are far from full-strength LTC Leela/Stockfish settings.
6. **What a stronger claim would require:** reproducible SPRT crossing on equal-version opponents, symmetric resources (no thread/hash/Syzygy asymmetry), longer time controls, both sides with Syzygy where applicable, and verifier-audited manifests — none of which currently show MAXXEN beating latest Stockfish or full-strength Leela at equal resources.

---

## 9. Repository Guide for Future Agents & Maintainers

### 9.1 File map (tracked at HEAD `5a5c653`, 127 files; polish adds ~14 root/`.github` files)

| Path | Contents / role |
|---|---|
| `CMakeLists.txt` | C++20/C11 project (`maxxen` 1.0.0), targets `maxxen-1.0.0`, `maxxen_fusion_tests`, `maxxen_ranker_cli`, `maxxen_config_uci_tests`, `maxxen_supervisor_tests`, static `fathom`; MSVC `/W4 /permissive-`, GCC/Clang `-Wall -Wextra -Wpedantic`; MinGW static runtime |
| `src/` + `include/maxxen/` | `main`, `config`, `process`, `time_manager`, `uci_engine`, `engine_supervisor`, `fusion`, `logger`, `ranker`, `syzygy`, `engine_types` |
| `third_party/` | `chess/chess.hpp` (MIT), `fathom/` (MIT) |
| `config/` | `maxxen.toml`, `maxxen.toml.template`, `maxxen_gpu.toml`, `maxxen_sf.toml`, `maxxen_sf_dev.toml`, `maxxen_triumvirate.toml`, `maxxen_auto.toml`, `baselines.lock`, `stockfish_dev.lock.json` |
| `schemas/` | `candidate_record_v1.json`, `manifest_v1.json`, `oracle_candidate_v1.json` |
| `scripts/` | 28 tracked Python/PowerShell tools: `run_sprt.py`, `lake_sync.py`, `fetch_stockfish_dev.py`, `fetch_triumviratus.py`, `update_stockfish_dev.py`, `lock_baselines.py`, `download_syzygy.py`, `sync_syzygy_lake.py`, `collect_positions.py`, `oracle_label.py`, `label_lc0.py`, `train_ranker.py`, `sweep_ranker.py`, `eval_ranker.py`, `ranker_features.py`, validators, Kaggle/Colab helpers, `env.ps1` |
| `tests/` | C++: `test_config_uci.cpp` (200 checks), `test_fusion.cpp`, `test_supervisor_tri.cpp`, `ranker_cli.cpp`. Python: `test_m1_uci.py`..`test_m4_ranker.py`, `test_m4_end_to_end.py`, `test_ranker_parity.py`, `test_run_sprt_config.py`, `test_run_sprt_llr.py`, `test_update_stockfish_dev.py`, `_m4_live_syzygy.py` |
| `docs/` | `MAXXEN_1.0.0_PLAN.md`, `M0_REPORT.md`..`M8_REPORT.md`, `MAXXEN_1.0.0_KNOWLEDGE_BASE.md` (this file) |
| `models/` | `.gitkeep`, eval/report JSONs; `.ranker` weights gitignored/archived on `H:` |
| `bench/` | `books/uho_200.epd` tracked; `books/`, `cutechess/`, `syzygy/`, `results/` gitignored |
| `kaggle/`, `notebooks/` | Kaggle kernel sources/metadata (Linux smoke, Lc0 CUDA test, BT4 label shallow/deep/deep2/deep3, M5 SPRT, account ping), Colab CUDA notebook |
| `stage/` | Gitignored staging + `knowledge_dumps/` + `kaggle_acc2/` local helpers |
| `engines/` | Gitignored external binaries (`stockfish-19/`, `stockfish-dev/`, `lc0/`, `triumviratus/`); only `.gitkeep` tracked |
| Root repo-standard files | `README.md`, `LICENSE` (MIT), `THIRD_PARTY_NOTICES.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md` (Contributor Covenant v2.1), `SECURITY.md`, `CITATION.cff`, `CHANGELOG.md`, `.gitignore`, `.gitattributes`, `.editorconfig` |
| `.github/` | `workflows/ci.yml`, `workflows/stockfish-auto-update.yml`, `dependabot.yml`, `CODEOWNERS`, `ISSUE_TEMPLATE/{bug_report.yml,feature_request.yml,config.yml}`, `pull_request_template.md` |

### 9.2 Build, run, test, CI commands

```powershell
# Windows PowerShell (portable toolchain in tools/)
. .\scripts\env.ps1
cmake -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build --parallel 4

# Linux/macOS
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build --parallel 4
```

```bash
# C++ headless tests (CI)
./build/maxxen_fusion_tests        # fusion, ranker, Syzygy (ranker/Syzygy skip if assets absent, exit 0)
./build/maxxen_config_uci_tests    # config + mock UCI (200 checks)
./build/maxxen_supervisor_tests    # mock SF+Tri parallel search, fallback, JSONL
# UCI headless smoke (auto SF-only profile)
printf 'uci\nquit\n' | ./build/maxxen-1.0.0 --config config/maxxen_auto.toml --thread-budget 4
# Python stdlib CI suite
python -m py_compile scripts/*.py tests/*.py
python tests/test_update_stockfish_dev.py       # 7 tests
python tests/test_run_sprt_llr.py
# test_run_sprt_config.py needs gitignored stage/ fixtures (see .github/workflows/ci.yml) and MAXXEN_HOME
```

```bash
# Run profiles
./build/maxxen-1.0.0 --config config/maxxen_auto.toml --thread-budget 4   # Option B SF-only auto
./build/maxxen-1.0.0 --config config/maxxen_sf_dev.toml                   # M7 final SF-only release
./build/maxxen-1.0.0 --config config/maxxen_triumvirate.toml              # optional M8 Triumvirate
./build/maxxen-1.0.0 --config config/maxxen.toml                          # legacy M4 CPU+Lc0 hybrid
./build/maxxen-1.0.0 --config config/maxxen_gpu.toml                      # legacy M6 GPU deep-BT4
```

### 9.3 GitHub Actions workflows

- **CI (`.github/workflows/ci.yml`, 5,579 B, SHA `071fec0ef6de26561a7228ac10900469bec8535b2cbcc6c05a134668f019fd23`):** on `push`/`pull_request` to `main` + `workflow_dispatch`; `permissions: contents: read`; concurrency cancel-in-progress.
  - Job `cpp` (ubuntu-latest): optional ccache cache, CMake Release configure/build, run `maxxen_fusion_tests`, `maxxen_config_uci_tests`, `maxxen_supervisor_tests`, UCI headless smoke asserting `uciok` and exact stderr line `auto_thread_profile budget=4 branch=sf_only sf_threads=4 mpv=1 tri=off mode=hybrid`.
  - Job `python` (ubuntu-latest, Python 3.12): `py_compile scripts/*.py tests/*.py`; `test_update_stockfish_dev.py`; `test_run_sprt_llr.py`; `fetch/update --help` + `config/stockfish_dev.lock.json` sanity; creates gitignored `stage/` fixture stubs and runs `test_run_sprt_config.py` with `MAXXEN_HOME=${{ github.workspace }}`. No secrets, no external engine downloads, no network-dependent tests.
  - **Actions note:** the workflow status badge turns green after repository Actions is enabled and the workflow runs on GitHub; local clean-archive simulation of the exact CI steps PASSED.
- **Stockfish Auto-Update (`.github/workflows/stockfish-auto-update.yml`, 3,005 B, SHA `4764cf56624cf1c6de0c9f596f9c3e924bc6f914551fdf1cbd7827a7c5308e47`):**
  - Schedule: **monthly on the 1st at 06:23 UTC ≈ every 30 days** (`cron: "23 6 1 * *"`; cron cannot express an exact 30-day interval; aligned from the initial 6-hour cron during repo polish).
  - Triggers: `workflow_dispatch` (optional `dry_run` boolean) + `push` on `main` touching the workflow, updater, fetch script, or its unit test.
  - Permissions `contents: write`; runs `tests/test_update_stockfish_dev.py`, `scripts/update_stockfish_dev.py` (with `--dry-run` if requested), validates pin files/fetch script, Linux end-to-end fetch check when updated, commits/pushes changed `scripts/fetch_stockfish_dev.py` + `config/stockfish_dev.lock.json` as `github-actions[bot]` with `chore(stockfish): auto-update to <tag> [skip ci]`.
  - Current live pin: `stockfish-dev-20261229-8af363cd`; after an auto-update run `python scripts/fetch_stockfish_dev.py` locally; `python scripts/update_stockfish_dev.py --check` prints `STATUS=up_to_date|update_available`.
- **Dependabot (`.github/dependabot.yml`, 517 B, SHA `f70892bfb261e54f57dd37085624eb9f184109ad9321b09309c8f248dbcf3806`):** monthly `github-actions` updates (grouped; prefix `ci`); no pip ecosystem (Python stdlib-only, no requirements manifest).

### 9.4 Governance, protected files, release/verification process

- **License/governance:** MIT `LICENSE` (`Copyright (c) 2026 MAXXEN Contributors / xmanya26911-bit`); `third_party/` MIT licenses preserved verbatim; external engines and tools (Stockfish, Lc0, Triumviratus 9.0, CuteChess CLI) are separate GPL-3.0 executables not redistributed; `CONTRIBUTING.md` (prereqs, build/test, coding standards, protected table, PR process, no copyleft copying into MIT tree); `CODE_OF_CONDUCT.md` (Contributor Covenant v2.1); `SECURITY.md` (GitHub Security Advisories, scope incl. UCI supervisor/process/TOML/JSONL/Syzygy/ranker and SHA-256 verification in download scripts); `CITATION.cff` (CFF 1.2.0, version 1.0.1, date-released 2026-12-30); `CHANGELOG.md` (Keep a Changelog; `[1.0.1] - 2026-12-30` tagged release containing M7/M8/Option B/auto-update/polish; historical `[1.0.0] - 2026-12-29` at `f05f845`).
- **Protected baselines (hashes in §6.1):** do not edit without explicit audit, re-lock, disclosure, and maintainer approval. `config/maxxen_auto.toml` and `config/maxxen_triumvirate.toml` are guarded by `maxxen_config_uci_tests` (200 checks) but not hash-frozen. `scripts/fetch_stockfish_dev.py` is only updated via `scripts/update_stockfish_dev.py` AUTO-PIN or verified PRs.
- **Release / update checklist:** make changes on a branch → run C++ build + 3 C++ tests + headless UCI smoke + Python stdlib tests → confirm protected hashes unchanged → update docs/CHANGELOG → pass CI → commit/push → (for releases) tag + publish release notes/assets (binaries/rankers are gitignored and attached/archived separately) → archive any new artifacts with `scripts/lake_sync.py` + `--verify-manifest`.
- **Tag note:** latest release tag **`v1.0.1`** points to the final `main` release commit containing M7/M8/Option B/auto-update/polish (CITATION.cff `version: 1.0.1`, `date-released: 2026-12-30`); historical tag `v1.0.0` remains at `f05f845` (M6).

---

## 10. FAQ & Glossary

### 10.1 FAQ (20 Q&As)

1. **Is MAXXEN 1.0.0 the world's best chess engine or stronger than Stockfish/latest Leela?** No such claim. The only verified SPRT bound crossing (`+63.88 Elo`, LLR `+3.3415`) compares internal newer official Stockfish `dev-20261229-8af363cd` vs older Stockfish 19 on an equal-resource 1 s/move profile. Against the same latest Stockfish dev at equal resources, wrapper controls are ~50%.
2. **What is MAXXEN 1.0.0 then?** A C++20 hybrid UCI engine supervisor + fusion wrapper that merges MultiPV candidates from independently updateable engines with phase weights, safety gates, 5-piece Syzygy, JSONL logging, and an optional trained MLP ranker (`MaxxenRanker`). Levels 1+2+3 all ship in 1.0.0.
3. **What does the default profile run?** Option B (`config/maxxen_auto.toml`): official Stockfish latest dev only, SF-only hybrid path, auto thread budget (budget <8 → `min(4,budget)`T MPV1; ≥8 → 8T MPV1; tri/lc0/ranker off). No GPU, Lc0, or ranker download required.
4. **Why is Lc0 disabled in the recommended profiles?** M7 found GPU/2×T4 hybrid SPRTs inconclusive and SF19 wrapper arms negative; CUDA Lc0 needs a GPU and adds orchestration overhead. Lc0 profiles (`maxxen.toml`, `maxxen_gpu.toml`) remain for legacy/GPU experiments.
5. **What is Triumviratus 9.0 and is it enabled by default?** Official `Tors3/Triumviratus` v9.0, a GPL-3.0 C++ UCI engine with embedded 205 MB NNUE `nn-lex-hortensia.nnue` (bench 172,532). M8 adds optional `[engines.triumviratus]` + `fusion.mode="triumvirate"` + `config/maxxen_triumvirate.toml`. Never auto-enabled.
6. **What is Option B?** The user-approved M8 auto thread-budget profile (`config/maxxen_auto.toml`, `--thread-budget N` / `MAXXEN_THREAD_BUDGET` / hardware concurrency): SF-latest-only base; intentionally avoids dubious 2T+2T splitting by default; Triumviratus stays optional.
7. **Why did M7's SPRT cross +2.944?** Because the internal engine was a newer official Stockfish dev build than opponent Stockfish 19 over 352 pooled games (59.09%, +63.88 Elo, LLR +3.3415), with wrapper controls ~50.83% over 120 g. It proves that documented version comparison, not fusion superiority over latest SF/Leela.
8. **Is the local 160 g Syzygy arm also a strength proof?** No — 50W/77D/33L, +37.05 Elo CI95 [−1.56, +76.60], LLR +0.8238 sits inside ±2.944 with CI crossing 0 and uses Maxxen-only Syzygy (asymmetric). Directional only.
9. **Did the M8 2T+2T Triumvirate fusion work?** Functionally yes (0 warnings/forfeits, JSONL schema, deterministic parity ~5e-7), but the 8-game/arm pilot was provisionally negative/neutral (a1 0/4/4, a2 2/2/4) with an extreme White/Black split (combined 24 g: White 5W/7D/0L, Black 0W/0D/12L). No strength claim over latest SF dev or Tri 9.0.
10. **Does MaxxenRanker help?** On deep-BT4 offline oracle regret, `ced993d2` improved substantially over M4/SF/Level-2 and was promoted as GPU-only Profile B (`maxxen_gpu.toml`). Under SF-only it gave no meaningful uplift (robust |Δ test_all| ≤ 15e-6, CIs span 0), and Lc0-trained models are OOD without Lc0 features → ranker off in SF-only/Triumvirate profiles.
11. **Why are offline regret numbers not Elo?** They measure mean regret against oracle labels on sampled positions (proxy); they do not measure game outcomes. Only paired CuteChess SPRT games with W/D/L + LLR are strength evidence.
12. **How does Stockfish auto-update work?** GitHub Actions workflow `.github/workflows/stockfish-auto-update.yml` runs monthly (1st 06:23 UTC, cron `23 6 1 * *` ≈ every 30 days) + manual `workflow_dispatch` (`dry_run`) + push triggers; `scripts/update_stockfish_dev.py` selects the newest official release with both universal assets, verifies archive/binary SHA-256, probes Linux UCI, and commits updated pin files if changed.
13. **What hardware is needed?** For SF-dev CPU profiles: any x86-64 multi-thread CPU with enough RAM (4T/512 MB). Local dev box: Ryzen 5 5600GT 6C/12T, 7.4 GB RAM, no CUDA. GPU deep-BT4 hybrid requires an NVIDIA CUDA GPU with BT4 net (`cuda-fp16`, tested on Kaggle T4; other GPUs untested for nps).
14. **Is MAXXEN one binary or several?** One C++20 UCI binary (`maxxen-1.0.0[.exe]`) that spawns external child engine binaries configured in TOML. Engines/weights/tablebases/books are gitignored and fetched separately.
15. **Where is data stored?** Local staging/builds on `D:\MAXXENCHESS`; authoritative cold data/baselines/models/manifests on `H:\MAXXENCHESS` (6.5 TB quota) synced via `scripts/lake_sync.py`; code on GitHub; Kaggle for API-driven Linux CPU/GPU runs.
16. **How do I fetch the engines?** `python scripts/fetch_stockfish_dev.py` (verified official SF dev → `engines/stockfish-dev/`), `python scripts/fetch_triumviratus.py` (verified Tri 9.0 → `engines/triumviratus/`), `python scripts/download_syzygy.py` (3-4-5 Syzygy). SF19 is installed manually/pinned under `engines/stockfish-19/` and never modified by fetch scripts.
17. **How do I verify tests?** See §9.2 / README Verification: C++ `maxxen_config_uci_tests` (200 checks), `maxxen_fusion_tests`, `maxxen_supervisor_tests`; Python `py_compile`, `test_update_stockfish_dev.py`, `test_run_sprt_llr.py`, `test_run_sprt_config.py`; optional full integration `test_m1_uci.py`..`test_m4_end_to_end.py`, `test_ranker_parity.py`, `validate_oracle_record.py`, `lake_sync.py --verify-manifest`.
18. **What is the license?** MAXXEN's own code/docs are MIT (`LICENSE`). Vendored `chess.hpp` and Fathom are MIT. External engines and tools (Stockfish, Lc0, Triumviratus 9.0, CuteChess CLI) are GPL-3.0 binaries, not redistributed; download them from upstream under their licenses (`THIRD_PARTY_NOTICES.md`).
19. **Why is the auto 8T branch flagged as resource-asymmetric?** With budget ≥8, MAXXEN gives Stockfish 8 threads while typical opponent arms use 4; any result from that branch must be labelled/disclosed separately from equal-resource 4T matches.
20. **What would prove MAXXEN beats latest Stockfish at equal resources?** A verifier-audited paired SPRT crossing (`|LLR| ≥ 2.944` in MAXXEN's favor) against the **same** latest Stockfish version with symmetric threads/hash/time control/Syzygy and longer time controls — not yet achieved.

### 10.2 Glossary

- **UCI:** Universal Chess Interface — text protocol (`uci`, `isready`, `position`, `go`, `bestmove`, `info`, `setoption`) used by chess GUIs and engines.
- **MultiPV (MPV):** engine option returning top-N candidate moves in one search; higher MPV splits search effort; MPV1 = single best move.
- **MPV1 degeneration:** with a single SF candidate and no second engine, fusion mathematically reduces to SF top-1 (plus Syzygy root override when active).
- **NNUE:** Efficiently Updatable Neural Network evaluation used by Stockfish and Triumviratus (e.g., SF19 `nn-1a298aa575a0.nnue` SFNNv16; SF dev embedded `nn-36f9fbc7c134.nnue`; Tri embedded `nn-lex-hortensia.nnue`).
- **BT4:** Lc0's transformer neural-network architecture (`BT4-1024x15x32h-swa-6147500-policytune-332`), used with `cuda-fp16` backend in M5/M6/M7 GPU experiments.
- **T1:** Lc0's smaller transformer net (`t1-256x10-distilled-swa-2432500`), used only for local CPU ONNX smoke/feature labeling.
- **Syzygy WDL/DTZ:** endgame tablebases; **WDL** = win/draw/loss outcome (`[-2,+2]`), **DTZ** = distance to zeroing (pawn move/capture). MAXXEN uses 5-piece 3-4-5 files with Fathom.
- **SPRT:** Sequential Probability Ratio Test — stops a match when the log-likelihood ratio crosses bounds; for `elo0=0, elo1=10, alpha=beta=0.05`, bounds are `±2.944` (accept H1 at `+2.944`, H0 at `-2.944`, else inconclusive).
- **LLR:** Log-Likelihood Ratio — evidence for H1 (MAXXEN stronger by ≥ elo1) vs H0 (≤ elo0).
- **BayesElo:** rating model used by CuteChess for Elo estimates and SPRT LLR computations (MAXXEN's `run_sprt.py` reproduces CuteChess 1.5.1 LLR with `+0.5` prior).
- **Elo / CI95:** logistic rating scale; 95% confidence interval from the match model.
- **UHO / UHO-200:** `UHO_Lichess_4852_v1.epd` balanced opening book (2,632,036 positions); `bench/books/uho_200.epd` is the 200-line match slice shuffled deterministically per seed (`seed 20261229` M7, `20261230` M8); each slice = 4 openings × 2 colors = 8 games.
- **Oracle-Q / oracle regret:** labeled positions where each candidate is deep-probed (deep SF + high-visit Lc0 + Syzygy) to build target scores; mean regret = average gap between chosen move and best oracle move (proxy metric, not Elo).
- **CandidateRecord v1:** JSONL per-decision log schema (`schemas/candidate_record_v1.json`), additive across milestones.
- **MAXXENRANKER 2:** text weight format for the Level 3 MLP (49 v2 features, hidden 24/48, optional affine logit calibration folded into output layer).
- **CSV / SHA-256 manifest:** `lake_sync.py` record of every archived shard (`file`, `bytes`, `rows`, `sha256`, dataset id, tier, schema version).
- **H: data lake:** `H:\MAXXENCHESS` FUSE-rclone HF Storage volume with raw/labeled/disagreements/sprt/models/manifests tiers.
- **Triumviratus 9.0:** GPL-3.0 C++ UCI engine (`Tors3/Triumviratus` v9.0) with embedded NNUE, optional third engine in MAXXEN 1.0.0.
- **MaxxenRanker:** Level 3 candidate-ranking MLP (`models/maxxen1.0.0.ranker` / `maxxen1.0.0.deep_bt4.ranker`).
- **Option B:** SF-latest-only automatic thread-budget policy (M8 commit `5e5af41`).
- **CuteChess:** CLI chess match/SPRT harness (`cutechess-cli` 1.5.1).
- **SPRT bounds / LOS:** LLR bounds ±2.944; LOS = likelihood of superiority (e.g., M6 GPU 16 g vs Lc0CUDA 92.1%).

---

## 11. Website Blueprint

### 11.1 Site map (suggested)

| Page | Purpose | Primary content source |
|---|---|---|
| `/` Home | Hero, 3-level overview, stats strip, verified-results teaser, honesty block, CTAs | §1, §3, §7.1, §11.2–11.6 |
| `/architecture` | Diagram, Level 1/2/3, fusion formula, gates, Syzygy, telemetry, JSONL | §5, §11.9 |
| `/profiles` | Config matrix, Option B policy, fetch/build/run snippets, asset pins | §6, §9.2 |
| `/results` | Full M5/M6/M7/M8 tables, proxy vs SPRT labels, scope/caveats, limitations | §7, §8 |
| `/timeline` | M0→M8, Option B, auto-update, repo polish | §4 |
| `/roadmap` or `/about` | Origin story, mission, realism guardrails, governance/license | §2, §9.4 |
| `/docs` or `/faq` | FAQ, glossary, links to M0–M8 reports & knowledge base | §10, §12 |
| `/contribute` | Build/test, CI, protected files, contributing/security links | §9 |

### 11.2 Hero copy

- **Eyebrow:** `v1.0.1 · C++20 · UCI · MIT`
- **Headline:** **MAXXEN 1.0.0 — C++20 Hybrid Chess Engine System**
- **Subhead:** One UCI engine that supervises independently updateable grandmaster engines, merges MultiPV candidates with phase-aware fusion and 5-piece Syzygy, logs every decision, and ships with a Stockfish-latest-only automatic profile plus optional Triumviratus 9.0 fusion.
- **Primary CTAs:** `View Verified Results` · `Read M7/M8 Reports` · `GitHub Repository`
- **Secondary CTA:** `Browse Master Knowledge Base`

### 11.3 Feature cards

1. **Level 1 — Supervisor:** C++20 process supervision and UCI bridge, crash/hang fallback, swappable external engines without recompilation.
2. **Level 2 — Fusion Layer:** MultiPV merge, expected-score normalization, phase weights, disagreement detection, safety gates, 5-piece Syzygy root/non-root probing, `CandidateRecord v1` JSONL telemetry.
3. **Level 3 — MaxxenRanker:** Compact 49-feature MLP with confidence fallback and tactical floor; independently swappable weights (`maxxen1.0.0.ranker`, deep-BT4 `maxxen1.0.0.deep_bt4.ranker`).
4. **Profiles for Every Budget:** Option B automatic SF-latest-only (`maxxen_auto.toml`), M7 SF-only release (`maxxen_sf_dev.toml`), optional Triumvirate (`maxxen_triumvirate.toml`, SF dev + Triumviratus 9.0), legacy CPU+Lc0 and GPU/CUDA deep-BT4 hybrids.
5. **Evidence-First Engineering:** SHA-256 data lake with 1,121 manifests, deterministic fusion parity (~5e-7), verifier-audited reports, reproducible SPRT tooling, transparent failures.
6. **Always Current:** Monthly Stockfish auto-update workflow (SHA-256 verified Windows + Linux pins), Ubuntu GitHub CI, Dependabot, and governance-first repo hygiene.

### 11.4 Timeline component content

- **2026-12-28 · M0–M2:** Repo scaffold, immutable baselines lock (SF19/Lc0/UHO/CuteChess), C++20 Level 1 supervisor, Level 2 fusion + JSONL logging.
- **2026-12-28/29 · M3–M4:** 5-piece Syzygy, oracle-Q pipeline, Fathom integration, first `MaxxenRanker` (49 features, 17,195 B, `4c5e99a1…`), parity 4.985e-12.
- **2026-12-29 · M5–M6:** Kaggle T4 CUDA Lc0 + BT4 labeling, deep-BT4 GPU ranker (`ced993d2…`), GPU Profile B (`maxxen_gpu.toml`), GPU SPRT v4 inconclusive; tag `v1.0.0` at `f05f845`.
- **2026-12-29/30 · M7:** SF-only pivot, official Stockfish `dev-20261229-8af363cd`, 352-game SPRT crossing vs Stockfish 19 (59.09%, +63.88 Elo, LLR +3.3415), release commit `7c18bb3`; SF-only ranker rejected; local Syzygy arm directional (+37.05, LLR +0.824).
- **2026-12-30 · M8:** Triumviratus 9.0 integration (`5bced61`), 3-engine `triumvirate` mode, parity 5e-7, 8-game/arm pilot provisionally negative/neutral; **Option B** SF-latest-only auto profile (`5e5af41`).
- **2026-12-30 · Automation & release:** Stockfish auto-update workflow (`5a5c653`), now monthly (1st 06:23 UTC, ≈30 days) + CI + Dependabot + governance/polish, tagged and published as release **`v1.0.1`**.

### 11.5 Stats strip (website-ready)

- `352` games in final M7 SPRT pool
- `59.09%` score (`125W / 166D / 61L`)
- `+63.88 Elo` (CI95 `[+37.74, +90.76]`)
- `LLR +3.3415` (bound `+2.944`)
- `1,121` SHA-256 manifests in data lake **[DYNAMIC]**
- `3` swappable engine families (`Stockfish`, `Lc0`, `Triumviratus 9.0`)
- `3` architecture levels shipped in 1.0.0

### 11.6 Verified results table copy (with honesty labels)

| Result | Type | Sample | Outcome | Scope / caveat |
|---|---|---|---|---|
| M7 SF-only vs Stockfish 19 | **SPRT (verified crossing)** | 352 g | 125W/166D/61L, 59.09%, +63.88 Elo, LLR +3.3415 | SF dev-20261229-8af363cd vs SF19; equal 4T/512 MPV1; 1 s/move; UHO-200; Syzygy/ranker off; different Stockfish versions |
| Wrapper control SF19 vs SF19 | SPRT control | 120 g / 112 g | 50.83% (LLR +0.0144) / 52.23% (LLR +0.1970) | Calibrates pairing; ~50% |
| Local 5-piece Syzygy arm | SPRT (directional) | 160 g | 50W/77D/33L, 55.31%, +37.05 Elo, LLR +0.8238 | CI includes 0; Maxxen-only Syzygy; not pooled with Kaggle |
| M8 Triumvirate 2T+2T pilot | SPRT pilot (provisional) | 8 g/arm (32 g) | a1 −0.3247, a2 −0.0849, a3 +0.1080, a4 +0.0605 | All \|LLR\| < 2.944; no strength claim over latest SF dev / Tri 9.0 |
| M6 GPU SPRT v4 | SPRT (inconclusive) | 16/8/4 g | vs Lc0CUDA +0.226; vs SF19 −0.0795; ablation +0.0818 | All \|LLR\| < 2.944; functional PASS only |
| M6 deep-BT4 ranker | **Offline proxy** (oracle regret) | n=587 / 481 / 1068 | 0.002358 blended vs M4 0.003858, SF 0.003759, L2 0.003210 | Not Elo; regresses T1 CPU (0.004606 vs 0.003380) → GPU-only Profile B |
| M8 fusion parity | Deterministic check | 173+136+local+2,719 | 0 chosen mismatch, max \|fused diff\| ≈5e-7 | Not strength evidence |

### 11.7 Honesty / transparency block (place prominently)

> **What we claim:** One verified SPRT bound crossing (`+2.944`) for SF-only MAXXEN wrapping official Stockfish `dev-20261229-8af363cd` against Stockfish 19 on a documented equal-resource profile (352 games, 4T/512 MB, MultiPV 1, 1 s/move, UHO-200, Syzygy/ranker off): 125W/166D/61L (59.09%), +63.88 Elo (CI95 [+37.74, +90.76]), CuteChess BayesElo LLR +3.3415.
>
> **What we do NOT claim:** world's best; superiority over latest Stockfish or Triumviratus 9.0 at equal resources; full-strength Leela or long-time-control dominance; that the M8 2T+2T split or SF-only ranker improved strength. Same-version wrapper controls are ~50%, the M8 8-game/arm pilot is provisionally negative/neutral, offline regret metrics are proxies, and resource-asymmetric arms (auto 8T vs 4T; Maxxen-only Syzygy) are labelled separately. Every caveat is published.

### 11.8 SEO, social & CTAs

- **SEO title:** `MAXXEN 1.0.0 — C++20 Hybrid UCI Chess Engine Wrapper & Fusion System`
- **Meta description:** `MAXXEN 1.0.0 is an MIT-licensed C++20 UCI chess engine supervisor and fusion wrapper: Stockfish-latest-only automatic thread profile, optional Lc0 and Triumviratus 9.0 fusion, 5-piece Syzygy, MaxxenRanker MLP, JSONL telemetry, and a verifier-audited SPRT result (+63.88 Elo vs Stockfish 19).`
- **Keywords:** MAXXEN, chess engine, UCI wrapper, Stockfish, Stockfish dev, Leela Chess Zero, Lc0, Triumviratus 9.0, Syzygy tablebases, Fathom, C++20, MaxxenRanker, SPRT, BayesElo, CandidateRecord, chess fusion, open source chess engine, MIT.
- **Social blurb:** “MAXXEN 1.0.0 is a C++20 hybrid UCI chess engine system that supervises Stockfish and optional Lc0/Triumviratus 9.0, fuses MultiPV candidates with phase-aware weights and 5-piece Syzygy, logs every decision as JSONL, and ships an automatic Stockfish-latest-only profile. Its first SPRT bound crossing is real but scoped: newer official Stockfish dev vs Stockfish 19, 352 games, +63.88 Elo, LLR +3.3415. Limitations are published as openly as results. MIT-licensed, built M0–M8 with a SHA-256 data lake.”
- **CTA links:** GitHub `https://github.com/xmanya26911-bit/maxxenchess` · Latest release `https://github.com/xmanya26911-bit/maxxenchess/releases/tag/v1.0.1` · Reports `docs/M7_REPORT.md`, `docs/M8_REPORT.md`, `docs/MAXXEN_1.0.0_KNOWLEDGE_BASE.md` · License `LICENSE`.

### 11.9 Code snippets (website)

```bash
# 1) Recommended: Option B — Stockfish-latest-only automatic thread profile
python scripts/fetch_stockfish_dev.py
./build/maxxen-1.0.0 --config config/maxxen_auto.toml --thread-budget 4
# stderr: [maxxen] auto_thread_profile budget=4 branch=sf_only sf_threads=4 mpv=1 tri=off mode=hybrid

# 2) M7 final SF-only release profile (same binary, 5-piece Syzygy)
./build/maxxen-1.0.0 --config config/maxxen_sf_dev.toml

# 3) Optional M8 Triumvirate: Stockfish dev + Triumviratus 9.0 (2T + 2T, MPV2)
python scripts/fetch_triumviratus.py
./build/maxxen-1.0.0 --config config/maxxen_triumvirate.toml
```

```toml
# config/maxxen_auto.toml (Option B excerpt)
[engine]
auto_thread_profile = true
auto_8t_min_threads = 8
auto_sf_4t_threads = 4
auto_sf_8t_threads = 8
auto_sf_multipv = 1

[fusion]
mode = "hybrid"        # SF-only hybrid; Lc0/Tri/ranker disabled
syzygy_pieces = 5
```

```json
// CandidateRecord v1 JSONL emitted shape (src/logger.cpp; illustrative values, mode="triumvirate")
{"schema_version":1,"record_id":"..._r0","game_id":"...","ply":0,"fen":"...","phase":"opening","is_disagreement":true,"disagreement_reason":"move_mismatch","engine_lock_hash":"...","time_budget_ms":1000,"candidates":[{"move_uci":"e2e4","sf19_rank":1,"sf19_cp":25,"sf19_mate":null,"sf19_depth":20,"sf19_wdl":null,"sf19_pv":["e2e4","e7e5"],"lc0_rank":null,"lc0_policy":null,"lc0_q":null,"lc0_cp":null,"lc0_mate":null,"lc0_depth":null,"lc0_wdl":null,"lc0_visits":null,"tri_rank":1,"tri_cp":22,"tri_mate":null,"tri_depth":18,"tri_nodes":1500000,"tri_wdl":null,"tri_pv":["e2e4"],"tri_score":0.55,"in_tri":true,"syzygy_wdl":null,"syzygy_dtz":null,"tactical_flags":null,"fused_score":0.97,"ranker_logit":0.0,"ranker_prob":0.5,"ranker_used":false}],"fusion":{"engine_source":"fusion-triumvirate","chosen_move":"e2e4","weight_sf":0.5,"weight_tri":0.5,"tri_available":true,"weight_lc0":0.0,"ranker_weight":0.0,"ranker_used":false,"syzygy_used":false,"merged_count":2}}
```

### 11.10 Diagram & media ideas

- **Hero diagram:** Mermaid `flowchart TD` from §5.1 (UCI GUI → maxxen → Level 1 supervisor → engines → Level 2 fusion + Syzygy + Level 3 ranker → bestmove/telemetry/JSONL → H: lake).
- **Fusion decision pipeline:** horizontal step diagram: merge MultiPV → expected score → phase classification → weighted base + agreement bonus → safety gates → optional ranker blend → Syzygy root override → tie-break → bestmove.
- **Option B decision tree:** `budget < 8 → SF min(4,budget)T MPV1` / `budget ≥ 8 → SF 8T MPV1` (both SF-only hybrid, tri/lc0/ranker off).
- **M7 SPRT LLR progression chart:** v13 (0.937) → v13+v14 (1.463) → v13..v15 (2.156) → 328 g crossing (3.044) → final 352 g (3.342) with ±2.944 bound line.
- **M8 pilot/color-split chart:** White vs Black score for 2T+2T fusion (White .7083, Black .000) vs SF-dev-only 4T control (White .750, Black .4167).
- **Data lake flywheel:** Engine play → JSONL stage → H: lake manifests → oracle labeling (deep SF + BT4 Lc0 + Syzygy) → ranker training → model release → play.
- **Screenshots/log excerpts:** UCI session with `auto_thread_profile` stderr line; telemetry `info string maxxen ...`; `maxxen_config_uci_tests` `checks=200` PASS line.

### 11.11 Marketing do / don't claims

| ✅ DO say | ❌ DON'T say |
|---|---|
| “C++20 UCI supervisor and fusion wrapper for Stockfish, optional Lc0 and optional Triumviratus 9.0” | “World's strongest chess engine” / “beats Stockfish” / “beats Leela” |
| “Verified SPRT bound crossing: SF dev-20261229 vs Stockfish 19, 352 games, +63.88 Elo, LLR +3.3415” | “+63.88 Elo stronger than Stockfish” without the version/scope caveat |
| “Default Option B profile runs Stockfish latest only with automatic thread budgeting” | “MAXXEN fuses three engines by default” |
| “Optional Triumviratus 9.0 fusion mode with deterministic parity (~5e-7); M8 pilot provisional negative/neutral” | “Triumvirate fusion is stronger than Stockfish/Triumviratus” |
| “MaxxenRanker deep-BT4 beats baselines on offline oracle regret (proxy) in GPU profile” | “Ranker increases Elo” / “ranker improves SF-only play” |
| “~50% same-version wrapper control proves no wrapper inflation” | “Wrapper adds Elo to any engine” |
| “MIT-licensed own code; external engines are GPL-3.0 binaries fetched separately” | “Bundled Stockfish/Lc0/Triumviratus included in MIT license” |
| “Monthly Stockfish auto-update (~every 30 days) with SHA-256 verification” | “Continuously updated every hour” |

---

## 12. Source-of-Truth Index & Maintenance Notes

### 12.1 Primary sources

| Topic | Source |
|---|---|
| Plan, locked contracts, realism guardrails | `docs/MAXXEN_1.0.0_PLAN.md` |
| M0 environment, toolchain, baseline pins | `docs/M0_REPORT.md`, `config/baselines.lock`, `config/stockfish_dev.lock.json` |
| Level 1 / Level 2 / Level 3 details | `docs/M1_REPORT.md`, `docs/M2_REPORT.md`, `docs/M3_REPORT.md`, `docs/M4_REPORT.md`, `src/*.cpp`, `include/maxxen/*.hpp` |
| M5/M6 deep-BT4, tuning, GPU SPRT, Profile B | `docs/M5_REPORT.md`, `docs/M6_REPORT.md`, `models/maxxen1.0.0*.report.json` |
| M7 SF-only pivot, SPRT tables, local Syzygy arm | `docs/M7_REPORT.md`, `stage/knowledge_dumps/linux-sprt.md`, `stage/knowledge_dumps/tuner.md` |
| M8 Triumviratus, Option B, verification | `docs/M8_REPORT.md`, `stage/knowledge_dumps/engine-opt.md`, `stage/knowledge_dumps/tuner.md` |
| Governance/legal/citation/changelog | `LICENSE`, `THIRD_PARTY_NOTICES.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`, `CITATION.cff`, `CHANGELOG.md`, `stage/knowledge_dumps/gov-docs.md` |
| Workflows/CI/templates | `.github/workflows/ci.yml`, `.github/workflows/stockfish-auto-update.yml`, `.github/dependabot.yml`, `.github/CODEOWNERS`, `.github/ISSUE_TEMPLATE/*`, `.github/pull_request_template.md`, `stage/knowledge_dumps/engine-opt.md` |
| Ops timeline / stalls / pitfalls | `stage/knowledge_dumps/monitor.md`, `stage/knowledge_dumps/answersusersquestions.md` |
| Configs & schemas | `config/*.toml`, `schemas/candidate_record_v1.json`, `schemas/oracle_candidate_v1.json`, `schemas/manifest_v1.json` |
| Scripts & tests | `scripts/run_sprt.py`, `scripts/lake_sync.py`, `scripts/fetch_stockfish_dev.py`, `scripts/fetch_triumviratus.py`, `scripts/update_stockfish_dev.py`, `scripts/ranker_features.py`, `tests/*` |
| Cold data lake | `H:\MAXXENCHESS\manifests\*.json` (1,121 verified as of 2026-12-30), `H:\MAXXENCHESS\{raw,labeled,disagreements,sprt,models}\` |

### 12.2 Maintenance notes

- **Update this file whenever:** a milestone commit lands, a protected baseline changes (with audit/re-lock), the Stockfish pin advances (update §4/§6.3 or point to `config/stockfish_dev.lock.json` as live truth), a new config/profile is added, a new SPRT result is verified (update §1 stats + §7 tables + §11.6/§11.7 copy), or governance/workflow files change.
- **Never fabricate numbers:** all Elo/LLR/regret values must be copied from verifier-audited JSON summaries with engine versions, resources, time control, and book stated. Mark release-state nuances (tag vs `main`, latest `main` commit SHA, dynamic manifest counts, workflow badge status) explicitly.
- **Protected hashes are a tripwire:** verify `config/maxxen.toml` (`A4FEC30B…`), `maxxen_gpu.toml` (`52F9AF1A…`), `maxxen_sf.toml` (`1326E071…`), `maxxen_sf_dev.toml` (`1B622EA6…`), `baselines.lock` (`ACE8C5EE…`), `models/maxxen1.0.0.ranker` (`4C5E99A1…`), `models/maxxen1.0.0.deep_bt4.ranker` (`CED993D2…`) after any change.
- **Live pin truth:** `config/stockfish_dev.lock.json` + `scripts/fetch_stockfish_dev.py` AUTO-PIN block are the canonical current Stockfish pin; historical M7/M8 reports describe the versions tested at the time (`dev-20261229-8af363cd`).
- **Website build tips:** treat this file as content source; render tables verbatim for `/results`, reuse §11 copy for landing page, keep honesty block visible near any Elo claim, and link to the GitHub repo/reports for verification.
