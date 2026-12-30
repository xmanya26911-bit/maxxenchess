# Third-Party Notices

MAXXEN 1.0.0's own source code, configuration templates, scripts, tests, and
documentation are licensed under the MIT License (see `LICENSE`).

This file records third-party components referenced by, vendored into, or
used alongside MAXXEN, together with their licenses and provenance. Nothing
here grants additional rights beyond the upstream licenses; where upstream
projects distribute full license texts, those texts are preserved verbatim.

---

## 1. Vendored Source Dependencies (in this repository)

### 1.1 chess-library (`third_party/chess/`)

- **Component:** Header-only C++ chess library `chess.hpp`
- **Upstream:** <https://github.com/Disservin/chess-library>
- **Pinned commit:** `19b1ba5988df79135383892bd9c5131a7d2ce7b8` (2026-12-21)
- **Local files:** `third_party/chess/chess.hpp`, `third_party/chess/README.md`, `third_party/chess/LICENSE`
- **SHA-256 (from `config/baselines.lock`):** `8fe32a50b9a4ceab155ed357230679067d9331867dc433b126631f3360b20a26`
- **License:** MIT License
  - Copyright (c) 2023 disservin
  - License text: `third_party/chess/LICENSE`
- **Usage in MAXXEN:** FEN parsing and position tracking, move validation and canonicalization, material/phase features, and tactical move flags (capture/check/forcing).

### 1.2 Fathom (`third_party/fathom/`)

- **Component:** Fathom Syzygy tablebase probing library (C)
- **Upstream:** <https://github.com/jdart1/Fathom>
- **Pinned commit:** `c9c6fef0dddc05d2e242c183acf5833149ab676d`
- **Local files:** `third_party/fathom/src/{tbprobe.c,tbprobe.h,tbchess.c,tbconfig.h,stdendian.h}`, `third_party/fathom/README.md`, `third_party/fathom/LICENSE`
- **SHA-256 of `tbprobe.c` (from `config/baselines.lock`):** `8874ea804b249454de43e4d837cbf76531ed962cdc9682efed04f09513070600`
- **License:** MIT License
  - Copyright (c) 2013-2018 Ronald de Man
  - Copyright (c) 2015 basil00
  - Copyright (c) 2016-2025 by Jon Dart
  - License text: `third_party/fathom/LICENSE`
- **Provenance (per `third_party/fathom/README.md`):** Fathom derives from Ronald de Man's Syzygy probing code (Cfish `tbprobe.c`, including 7-man tablebase support), combined with MIT-licensed move generation and support code from Basil Falcinelli's original Fathom, reorganized by Jon Dart.
- **Usage in MAXXEN:** Built as the static `fathom` CMake target (with `TB_NO_THREADS`); wrapped by `src/syzygy.cpp` for 5-piece Syzygy WDL/DTZ root and non-root probing.

---

## 2. External Engines, Networks, Data, and Tools (NOT redistributed in this repository)

MAXXEN 1.0.0 is a C++20 UCI supervisor and fusion wrapper. It does **not**
redistribute, link against, or bundle external chess engine binaries,
networks, opening books, tablebases, or match harnesses. All such assets are
excluded from version control (`.gitignore`) and are fetched separately from
official upstream distribution points, typically with SHA-256 verification and
UCI identity checks in `scripts/`. Each component remains under its own
upstream license.

### 2.1 Stockfish (separate executable, fetched at runtime)

- **Upstream:** <https://github.com/official-stockfish/Stockfish>
- **Pinned baselines:**
  - Stockfish 19 (`sf_19`, commit `edb0d9db6731067ec50ce619ff372b463bc4dd5d`), manually locked in M0 under `engines/stockfish-19/` (gitignored) with external NNUE `nn-1a298aa575a0.nnue`.
  - Official Stockfish dev builds (e.g., `stockfish-dev-20261229-8af363cd`), fetched by `scripts/fetch_stockfish_dev.py` and auto-pinned by `scripts/update_stockfish_dev.py` / `.github/workflows/stockfish-auto-update.yml` into `engines/stockfish-dev/` (gitignored, universal x86-64 binaries with embedded NNUE).
- **License:** GPL-3.0 (see the `COPYING` file in the official Stockfish repository and release archives).
- **Relationship to MAXXEN:** Spawned as a child process over UCI pipes. Not bundled in this repository. Anyone redistributing Stockfish binaries or a combined work must comply with GPL-3.0 and obtain source from the official Stockfish project.

### 2.2 Leela Chess Zero / Lc0 (separate executable, optional)

- **Upstream:** <https://github.com/LeelaChessZero/lc0>
- **Pinned baselines:**
  - Primary CUDA SPRT baseline commit: `fbe586b620f4658bbfafb65fc707fb15320125ff` (2026-12-28T02:33:26Z), built from source in research environments.
  - Official release reference: `v0.33.0-rc0` (`9f45ea446baf9ce55e299250cde3053b7e93a035`), used for the local Windows `onnx-dml` protocol smoke build (`lc0-v0.33.0-rc0-windows-onnx-dml.zip`); stable reference `v0.32.1` (`fd71a2d921b689c5f479d3227c3806c8e272d9c5`).
- **Networks used with Lc0 (external data, not committed):**
  - `BT4-1024x15x32h-swa-6147500-policytune-332.pb.gz` (upstream URL `https://storage.lczero.org/files/networks-contrib/BT4-1024x15x32h-swa-6147500-policytune-332.pb.gz`; mirror listed in `config/baselines.lock`)
  - `t1-256x10-distilled-swa-2432500.pb.gz`
  - See `config/baselines.lock` for exact byte sizes and SHA-256 digests, and the Lc0 project for network licenses/terms.
- **License:** GPL-3.0 (see `COPYING` in the official Lc0 repository and release archives).
- **Relationship to MAXXEN:** Optional third-party child process (`engines.lc0.enabled = false` in the default SF-only and auto profiles; optional in `config/maxxen.toml` and `config/maxxen_gpu.toml`). Not bundled in this repository.

### 2.3 Triumviratus 9.0 (separate executable, optional)

- **Upstream:** <https://github.com/Tors3/Triumviratus>
- **Pinned release:** `v9.0` (<https://github.com/Tors3/Triumviratus/releases/tag/v9.0>), fetched by `scripts/fetch_triumviratus.py` into `engines/triumviratus/` (gitignored).
  - Assets: `Triumviratus_9.0_windows_universal.exe`, and Linux `avx512`, `avx2`, `avx2-nopext`, `sse41` variants; binaries embed `nn-lex-hortensia.nnue`.
  - Exact SHA-256 hashes: see `scripts/fetch_triumviratus.py` or `docs/M8_REPORT.md`.
- **License:** GPL-3.0 (per upstream repository/release; see the upstream `LICENSE`/`COPYING` file).
- **Relationship to MAXXEN:** Optional child process used only in explicit `fusion.mode = "triumvirate"` profiles (never enabled by `config/maxxen_auto.toml`). Not bundled in this repository.

### 2.4 CuteChess CLI 1.5.1 (benchmarking harness, not redistributed)

- **Upstream:** <https://github.com/cutechess/cutechess>
- **Local use:** `bench/cutechess/` (gitignored) for local benchmark and SPRT match runs (version 1.5.1 locked in `config/baselines.lock`).
- **License:** GNU General Public License v3.0 (`COPYING` in the CuteChess distribution).
- **Relationship to MAXXEN:** Invoked as an external match runner by `scripts/run_sprt.py` and local tests. Not redistributed in this repository.

### 2.5 Opening Book: `UHO_Lichess_4852_v1.epd` (benchmark data, not redistributed)

- **Source:** `official-stockfish/books` (<https://github.com/official-stockfish/books>)
- **Asset:** `UHO_Lichess_4852_v1.epd.zip`, SHA-256 `4e298f11e8acfa106babe02968f2e61582145e7874c59284690b20b9650e0e07`
- **Local path:** `bench/books/UHO_Lichess_4852_v1.epd` (174,889,110 bytes, 2,632,036 positions; gitignored), plus derived local slices (`bench/books/uho_200.epd`, tracked via `.gitignore` negation; `bench/books/dev_16.epd`, gitignored). See `config/baselines.lock` and `docs/M0_REPORT.md`.
- **Terms:** Refer to the upstream `official-stockfish/books` repository for provenance and terms. Not redistributed in this repository.

### 2.6 Syzygy 3-4-5 Piece Tablebases (benchmark data, not redistributed)

- **Source:** Lichess tablebase mirror <https://tablebase.lichess.ovh/tables/standard/> (3-4-5 WDL `.rtbw` + DTZ `.rtbz`), downloaded and SHA-256 verified against the official `sha256` manifest by `scripts/download_syzygy.py`.
- **Local path:** `bench/syzygy/` (290 files, 983,957,920 bytes; gitignored). See `config/baselines.lock` and `docs/M3_REPORT.md`.
- **Provenance:** Syzygy tablebases were created by Ronald de Man (see `third_party/fathom/README.md`). Refer to the Lichess tablebase server / Syzygy project for data terms. Not redistributed in this repository.

---

## 3. Python Environment and Optional Training Dependencies

MAXXEN's core scripts (`scripts/fetch_*.py`, `scripts/update_stockfish_dev.py`, `scripts/run_sprt.py`, schema validators, SPRT config/LLR tests) are written for Python 3.12 using the standard library only.

Optional offline training, labeling, and notebook workflows (`scripts/train_ranker.py`, `scripts/label_lc0.py`, `scripts/collect_positions.py`, `notebooks/*.ipynb`, `kaggle/*`) may use packages installed in the user's local environment (for example NumPy/PyTorch/ONNX/protobuf or helper clients). Those packages are **not** vendored in this repository and remain under their respective upstream licenses.

---

## 4. Trained Weights and Models

The small MaxxenRanker model files (`models/maxxen1.0.0.ranker`, `models/maxxen1.0.0.deep_bt4.ranker`) were trained by the MAXXEN project from generated candidate datasets and are covered by MAXXEN's MIT License when distributed; they are excluded from git history by `.gitignore` and archived separately with SHA-256 manifests (see `config/baselines.lock`).
