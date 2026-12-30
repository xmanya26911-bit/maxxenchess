# Contributing to MAXXEN

Thank you for contributing to **MAXXEN 1.0.0** (`maxxen-1.0.0`), a C++20 UCI
supervisor and fusion wrapper for independently updateable external chess
engines (Stockfish, optional Lc0, optional Triumviratus 9.0), 5-piece Syzygy
tablebases, and the optional MaxxenRanker candidate-ranking model.

By participating in this project, you agree to follow our
[Code of Conduct](CODE_OF_CONDUCT.md) and to license your contributions under
the project's [MIT License](LICENSE).

---

## 1. Prerequisites

### Building C++ targets

- **Compiler:** C++20-capable compiler:
  - GCC 11+ / MinGW-w64 GCC (local Windows builds use WinLibs MinGW-w64 `g++ 16.2.0`; `scripts/env.ps1` adds the portable toolchain under `tools/` if present)
  - Clang 14+
  - MSVC 2022 (`/W4 /permissive-`)
- **CMake:** >= 3.25 (enforced by `CMakeLists.txt`)
- **Build tool:** Ninja (recommended; `-G Ninja`) or your platform's default CMake generator
- **C standard:** C11 is used only for the vendored Fathom library (`third_party/fathom/src/tbprobe.c`)

### Running Python scripts and tests

- **Python 3.12+** (standard library only for core scripts and CI tests)
- Optional local tooling for full integration and training workflows: CuteChess CLI 1.5.1, `engines/stockfish-19/`, `engines/stockfish-dev/`, `engines/triumviratus/`, `engines/lc0/`, `bench/books/`, `bench/syzygy/`, and `models/*.ranker` (all gitignored; fetched separately)

Most C++ unit tests and stdlib Python tests do **not** require external engine
binaries, networks, or tablebases: C++ tests use self-executing mock UCI
engines and skip ranker/Syzygy subtests cleanly when local assets are absent.

---

## 2. Build and Test Commands

### Configure and build (Linux / macOS / Windows)

```bash
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --parallel 4
```

On Windows PowerShell with MinGW/Ninja:

```powershell
. .\scripts\env.ps1   # optional: portable tools under tools/
cmake -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build --parallel 4
```

### C++ tests (headless, required for every PR)

```bash
./build/maxxen_config_uci_tests    # config profiles + mock UCI tests (200 checks)
./build/maxxen_fusion_tests        # fusion, ranker, and Syzygy unit tests
./build/maxxen_supervisor_tests    # mock SF+Tri parallel search, fallback, JSONL
```

On Windows use `.exe` (e.g. `.\build\maxxen_config_uci_tests.exe`). Note:
`maxxen_fusion_tests` prints `RANKER_UNIT_TESTS_SKIP` / `SYZYGY_UNIT_TESTS_SKIP`
when local model/tablebase files are absent, and still exits 0.

### UCI headless smoke

```bash
printf 'uci\nquit\n' | ./build/maxxen-1.0.0 --config config/maxxen_auto.toml --thread-budget 4
```

Expected: `uciok` on stdout and on stderr:

```text
[maxxen] auto_thread_profile budget=4 branch=sf_only sf_threads=4 mpv=1 tri=off mode=hybrid
```

### Python checks (stdlib-only CI suite)

```bash
python -m py_compile scripts/*.py tests/*.py
python tests/test_update_stockfish_dev.py
python tests/test_run_sprt_llr.py
```

To run the `run_sprt.py` dry-run config tests on a clean checkout (they read
gitignored `stage/opt/profiles/*.toml` and `stage/sf_dev_20261229/*` fixture
paths under `MAXXEN_HOME`):

```bash
# Linux: set MAXXEN_HOME=<repo root>, create minimal stub files under stage/,
# then run:
python tests/test_run_sprt_config.py
```

See `.github/workflows/ci.yml` for the exact clean-checkout CI fixture setup.

### Optional full local integration tests

These require built binaries and locally installed engines/rankers/datasets:

```bash
python tests/test_m1_uci.py
python tests/test_m2_fusion.py
python tests/test_m3_pipeline.py
python tests/test_m4_ranker.py
python tests/test_ranker_parity.py --model models/maxxen1.0.0.ranker --data stage/labeled/oracle_q_seed1000_v2.jsonl.gz
python tests/test_m4_end_to_end.py --skip-match
```

### Fetching pinned external engines (optional, network required)

```bash
python scripts/fetch_stockfish_dev.py     # Stockfish dev universal -> engines/stockfish-dev/
python scripts/fetch_triumviratus.py      # Triumviratus 9.0 -> engines/triumviratus/
python scripts/download_syzygy.py         # 3-4-5 Syzygy -> bench/syzygy/ (SHA-256 verified)
```

These scripts verify archive and binary SHA-256 digests (and UCI identity where
applicable) and refuse to overwrite `engines/stockfish-19/`.

---

## 3. Coding Standards

### C++20 (`src/`, `include/`, `tests/`)

- C++20 with extensions disabled (`CMAKE_CXX_STANDARD 20`, `CMAKE_CXX_EXTENSIONS OFF`).
- Compile cleanly under `-Wall -Wextra -Wpedantic` (GCC/Clang) and `/W4 /permissive-` (MSVC). Do not add new warnings.
- Keep the `fathom` static library's `-w` (non-MSVC) / existing flags intact; do not edit `third_party/` unless pinning a documented upstream update with `LICENSE` intact and baseline re-lock.
- Preserve the additive `CandidateRecord v1` JSONL schema (`schemas/candidate_record_v1.json`): existing `required` fields must remain valid, new fields are optional/additive.
- Preserve backwards-compatible behavior for existing profiles and telemetry strings (non-`triumvirate` hybrid/single telemetry strings are expected to stay byte-identical).
- Use portable process handling for Windows (`CreateProcessW`) and POSIX (`fork`/`execvp`, `SIGPIPE` ignored).
- Keep public headers in `include/maxxen/` self-contained and include-guarded.

### Python (`scripts/`, `tests/`)

- Python 3.12, `from __future__ import annotations`, standard library first.
- Deterministic CLI behavior; support `--help` and dry-run/check modes where practical.
- Validate JSON schemas and compute SHA-256 before trusting downloaded or staged artifacts.

### Profiles, text files, and line endings

- Configuration files (`config/*.toml`) and text files must be UTF-8 **without BOM**, LF line endings (see `.gitattributes` and `.editorconfig`). PowerShell `Set-Content -Encoding UTF8` writes a BOM that breaks config parsing; use LF/no-BOM tooling.
- Do not commit binaries, engine executables, `.nnue` networks, `.ranker`/`.onnx` weights, Syzygy files, `stage/` outputs, or `bench/results/`.

### Evidence and benchmarking honesty

- Any Elo/SPRT claim must include verified W/D/L, SPRT LLR, engine names and versions, thread/hash budgets, time control, opening book, and scope disclosures.
- Never claim strength over full-strength Stockfish/Lc0/Triumviratus or generalize across engine versions or resource-asymmetric arms (e.g., 8T auto vs 4T opponent).
- Record negative and inconclusive results honestly in reports and PR descriptions.

### No secrets

- Never commit API keys, tokens, credentials, or personal data. CI relies on GitHub's default `GITHUB_TOKEN` with minimal permissions.

---

## 4. Protected Files and Configurations

The following deployed baseline profiles and locks are **protected**. Do not
modify them without an explicit audit, re-lock, disclosure, and maintainer
approval:

| File | Role | SHA-256 prefix |
|---|---|---|
| `config/maxxen.toml` | M4 CPU default hybrid profile | `A4FEC30B` |
| `config/maxxen_gpu.toml` | M6 GPU/CUDA deep-BT4 profile | `52F9AF1A` |
| `config/maxxen_sf.toml` | M7 SF19-only baseline | `1326E071` |
| `config/maxxen_sf_dev.toml` | M7 final SF-only profile | `1B622EA6` |
| `config/baselines.lock` | Immutable baseline lock manifest | `ACE8C5EE` |
| `models/maxxen1.0.0.ranker` | M4 CPU ranker model (gitignored) | `4C5E99A1` |
| `models/maxxen1.0.0.deep_bt4.ranker` | M6 GPU deep-BT4 ranker (gitignored) | `CED993D2` |

Notes:

- `config/maxxen_auto.toml` and `config/maxxen_triumvirate.toml` (M8 Option B and optional Triumvirate profiles) are guarded by `maxxen_config_uci_tests`; changes must keep all 200 unit checks passing and update docs/changelog.
- `third_party/chess/chess.hpp` and `third_party/fathom/` are pinned in `config/baselines.lock`; do not modify vendored code in place.
- `scripts/fetch_stockfish_dev.py` is updated only via `scripts/update_stockfish_dev.py` (AUTO-PIN block) or verified PRs.
- Add new experiments under `stage/` or new profiles rather than altering protected baselines.

---

## 5. Pull Request Process

1. **Open or reference an issue** using the templates under `.github/ISSUE_TEMPLATE/` (`bug_report.yml` or `feature_request.yml`). For security vulnerabilities, follow [SECURITY.md](SECURITY.md) instead of opening a public issue.
2. **Branch from `main`** and keep each PR focused on one logical change.
3. **Make changes** following the coding standards and protected-file rules above.
4. **Update documentation and changelog**:
   - Update `CHANGELOG.md` under `## [Unreleased]` for user-visible changes.
   - Update `README.md` and/or `docs/M*_REPORT.md` when behavior, profiles, CLI flags, or automation change.
5. **Run verification** and paste commands/results (or fill out `.github/pull_request_template.md`):
   - C++ Release build + `maxxen_config_uci_tests`, `maxxen_fusion_tests`, `maxxen_supervisor_tests`
   - Python `py_compile`, `test_update_stockfish_dev.py`, `test_run_sprt_llr.py`, and `test_run_sprt_config.py` (if `run_sprt.py` or configs changed)
6. **Pass CI** (`.github/workflows/ci.yml` runs on push/PR to `main`: Ubuntu C++ build + headless unit tests + UCI auto-profile smoke; Python syntax + stdlib tests + pin manifest validation).
7. **Review**: Maintainers review for correctness, portability, protected-baseline preservation, schema compatibility, and honest evidence reporting.
8. **Automation updates**: Dependabot keeps GitHub Actions versions updated monthly; Stockfish auto-update pins are refreshed on the monthly (≈30-day) `stockfish-auto-update.yml` schedule (with `dry_run` manual dispatch and `test_update_stockfish_dev.py` validation).

### License and provenance for contributions

- By submitting a pull request, you agree that your contributions are licensed under the MIT License (`LICENSE`) and confirm you have the right to submit them.
- Do **not** copy GPL-3.0 or other copyleft source code from Stockfish, Lc0, Triumviratus, CuteChess, or other projects into MAXXEN's MIT source tree. External engines must remain separate executables invoked over UCI.
- New vendored third-party source must include its upstream URL, pinned commit/version, SHA-256, and verbatim `LICENSE`, and be recorded in `THIRD_PARTY_NOTICES.md`.
