# M1 Report — Level 1 C++20 Hybrid Orchestrator

**Milestone:** M1 (complete; verified by `tests/test_m1_uci.py` -> `VERDICT: PASS`)
**Date (UTC):** 2026-12-28

---

## 1. Implemented Components (`src/`, `include/maxxen/`)

| Module | Responsibility |
|---|---|
| `process.hpp/.cpp` | Windows Win32 child-process supervisor (`CreateProcessW`, anonymous stdin/stdout/stderr pipes, dedicated stdout/stderr reader threads, thread-safe line queue with timeouts/EOF detection, clean `quit`/termination shutdown). |
| `config.hpp/.cpp` | Minimal TOML parser + typed `Config`/`EngineConfig` loader; `${MAXXEN_HOME}` expansion and relative path resolution; defaults aligned with pinned baselines. |
| `time_manager.hpp/.cpp` | `GoParams` parsing and `TimeBudget` computation: handles `movetime`, `depth`/`nodes`, clock (`wtime/btime/winc/binc/movestogo`), `infinite`/`ponder`; derives watchdog hard timeouts and fallback search budgets. |
| `uci_engine.hpp/.cpp` | UCI engine lifecycle wrapper: `uci`/option parsing, config-driven `setoption` application (Threads/Hash/MultiPV/Move Overhead for SF19; Threads/MultiPV/MiniBatchSize + `--weights`/`--backend` args for Lc0), `isready`, `position`, `go`, `stop`, `bestmove`/`info` parsing, `waitBestmove` with stop-request handling and timeout grace. |
| `engine_supervisor.hpp/.cpp` | Level 1 supervisor owning independent SF19 and Lc0 process instances: startup, health checks, lazy restart on crash/hang, primary/secondary selection, synchronous fallback to secondary engine if primary dies mid-search, clean shutdown. |
| `main.cpp` | Full async UCI frontend/session controller: responds to `uci`, `isready`, `ucinewgame`, `setoption`, `position`, `go`, `stop`, `ponderhit`, `quit`; runs searches on a worker thread so `stop` and `quit` remain responsive; tracks side-to-move for clock allocation; emits `info string maxxen engine=<name> primary=<name> fallback=<0|1> time_ms=<ms>` telemetry. |

### UCI Options Exposed (Playable in Arena / CuteChess)
- `PrimaryEngine` combo: `stockfish` | `lc0`
- `Move Overhead` spin (0–5000 ms)
- `ConfigFile` string — reload alternate TOML without rebuilding
- `StockfishPath` string — swap SF19 executable path without rebuilding
- `Lc0Path` string — swap Lc0 executable path without rebuilding
- `Verbose` check

### Local Config (`config/maxxen.toml`)
- **Stockfish 19** primary: `engines/stockfish-19/stockfish.exe`, 4 threads, 512 MB hash, MultiPV 5, `search_grace_ms = 1000`.
- **Lc0** secondary/smoke: `engines/lc0/onnx-dml/lc0.exe`, `--backend=onnx-cpu`, T1 transformer net (`t1-256x10-distilled-swa-2432500.pb.gz`), 2 threads, MultiPV 3, `search_grace_ms = 8000` (local CPU ONNX warmup grace; Kaggle CUDA profile will use `cuda-fp16` + BT4-it332 with smaller grace).

---

## 2. Verification Evidence

Command: `python D:\MAXXENCHESS\tests\test_m1_uci.py`

- `[1/7]` Handshake + options: `uciok`, all options present, `isready` -> `readyok` in **0.38s** (both SF19 + Lc0 started).
- `[2/7]` Stockfish depth 8 search: `bestmove=e2e4` in **0.07s** (`engine=stockfish`, `fallback=0`).
- `[3/7]` `go infinite` + `stop`: returned `bestmove=e2e4` in **0.00s** after stop.
- `[4/7]` `PrimaryEngine` swap via UCI option: Lc0 `go movetime 300` -> `bestmove=d2d4` in **2.04s**; restored Stockfish -> `bestmove=e2e4`.
- `[5/7]` Crash recovery: killed Stockfish child PID mid-search (`go movetime 2500`); detected `engine exited while searching`; fallback Lc0 returned `bestmove=d2d4` in **1.06s** (`engine=lc0`, `fallback=1`); next search lazily restarted Stockfish and returned `bestmove=e2e4` in **0.43s** (`engine=stockfish`, `fallback=0`).
- `[6/7]` Config-driven engine swap without rebuild: launched with alternate TOML (`primary = "lc0"`, `StockfishPath = stockfish-alt.exe`), served Lc0 move `d2d4`, then swapped back to alt-path Stockfish via UCI option and served `e2e4`.
- `[7/7]` **CuteChess 1.5.1 2-game match** (`maxxen-1.0.0.exe` vs Stockfish 19, `tc=2+0.02`, `dev_16.epd`): completed cleanly in **11.5s**, results `['1/2-1/2', '1-0']`, PGN written to `bench/results/m1_cutechess.pgn` (archived to `H:\MAXXENCHESS\sprt\m1\m1_cutechess.pgn`).
- **`VERDICT: PASS`** (exit 0).

---

## 3. What Remains Out of Scope for M1 (Planned Next)

- **M2 (Level 2 Fusion Layer):** parallel MultiPV candidate extraction from SF19 + Lc0, eval/WDL normalization, disagreement detector, position routing/escalation, 5-piece Syzygy tablebases, JSONL disagreement logger (CandidateRecord v1), and Kaggle CUDA Lc0 build at pinned commit `fbe586b6...` with BT4-it332 net.
- **M3–M4:** data lake/oracle-Q labeling pipeline and trained `MaxxenRanker` (`models/maxxen1.0.0.ranker`).
- **M5–M6:** closed-loop SPRT tuning and `MAXXEN 1.0.0` release packaging.
