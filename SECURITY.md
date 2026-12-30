# Security Policy

## Supported Versions

| Version | Branch / Tag | Supported |
|---|---|---|
| 1.0.1 | `main` and release tag `v1.0.1` | Yes (current release) |
| 1.0.0 | historical tag `v1.0.0` (`f05f845`, M6) | No (superseded; upgrade to `v1.0.1`) |
| Earlier pre-release commits | Any other commit | No |

Security fixes are applied to `main`. The latest release tag `v1.0.1` contains
the M7 SF-only profile, M8 Triumviratus/Option B integration, monthly Stockfish
auto-update, CI/governance polish, and the master knowledge base; always check
the commit SHA when reporting.

## Reporting a Vulnerability

Please **do not** open a public GitHub issue for security vulnerabilities.

Instead, report vulnerabilities privately through **GitHub Security
Advisories**:

1. Go to the repository: <https://github.com/xmanya26911-bit/maxxenchess>
2. Open the **Security** tab and click **Report a vulnerability**
   (direct link: <https://github.com/xmanya26911-bit/maxxenchess/security/advisories/new>)
3. Include:
   - Affected MAXXEN version, commit SHA, and platform (Windows / Linux)
   - Affected component and config profile
   - Reproduction steps or proof-of-concept (with any secrets/private data redacted)
   - Potential impact and suggested remediation, if known

You can expect a best-effort acknowledgment and coordinated disclosure once the
report is triaged and a fix or mitigation is prepared. This is a community
project maintained on a best-effort basis; please allow reasonable time for
investigation before public disclosure.

Never include API tokens, credentials, private network addresses, or unrelated
personal data in issues, pull requests, logs, or advisories.

## Scope

### In scope

- **C++20 engine (`maxxen-1.0.0` and test binaries):**
  - UCI protocol parsing and command handling (`uci`, `setoption`, `position`, `go`, `stop`, `isready`, `ucinewgame`, `quit`), malformed or oversized inputs
  - Process supervision: Windows `CreateProcessW` and POSIX `fork`/`execvp` spawning, argument quoting/injection, pipe handling, crash/hang cleanup, `SIGPIPE` handling
  - Config TOML parser (`src/config.cpp`), `${MAXXEN_HOME}` path expansion, thread-budget resolution
  - CandidateRecord v1 JSONL logging (`src/logger.cpp`), ranker model loading (`src/ranker.cpp`), and Syzygy/Fathom probing (`src/syzygy.cpp`) on attacker-supplied or malformed local files
  - Path handling for UCI setoptions (`EvalFile`, `SyzygyPath`, engine path options)
- **External binary and data download/verification scripts:**
  - `scripts/fetch_stockfish_dev.py` and `scripts/fetch_triumviratus.py`: archive/binary SHA-256 verification enforcement, safe archive member extraction (no zip/tar path traversal or member confusion), refusal to modify pinned `engines/stockfish-19/` directories, UCI identity verification
  - `scripts/update_stockfish_dev.py`: official release selection, archive and binary SHA-256 verification (including GitHub asset digests when present), Linux UCI probe, safe updates to the `AUTO-PIN` block and `config/stockfish_dev.lock.json`
  - `scripts/download_syzygy.py`: SHA-256 manifest verification before moving files into `bench/syzygy/`
  - GitHub Actions workflows (`.github/workflows/*.yml`): workflow injection or privilege escalation, unsafe handling of auto-update commits/pins
- **Python tooling:**
  - `scripts/run_sprt.py` and other scripts: command injection when constructing CuteChess invocations, unsafe temp-file/staging behavior, path handling with untrusted config or book paths
- **Repository hygiene:**
  - Accidental exposure of secrets, tokens, or credential files

### Out of scope

- Vulnerabilities in third-party chess engines, networks, or tools (Stockfish, Leela Chess Zero / Lc0, Triumviratus, CuteChess, Syzygy tablebases, UHO book) - report those to their upstream projects
- Vulnerabilities in optional third-party Python packages installed in a user's local environment
- User-manually-placed untrusted binaries placed under gitignored `engines/` directories (users are expected to use the pinned SHA-256 fetch scripts or trusted upstream releases)
- Local denial-of-service from configured resource limits (e.g., user intentionally setting huge `Hash`/`Threads` values or pointing at malformed local tablebases/models in their own config)
- GitHub platform, runner infrastructure, or third-party hosting outages

## Security Practices and Notes

- **No secrets committed:** This repository does not require or store API keys, tokens, passwords, or private credentials. CI uses GitHub's built-in `GITHUB_TOKEN`; normal CI runs with `contents: read`, and the Stockfish auto-update workflow uses `contents: write` scoped to updating pinned Stockfish files.
- **SHA-256 verification:** Engine and tablebase download scripts verify SHA-256 digests against pinned values or upstream manifests before installing assets. Do not edit the `AUTO-PIN` block in `scripts/fetch_stockfish_dev.py` by hand.
- **No external binaries distributed:** Engine binaries, networks, and ranker models are excluded from version control (`.gitignore`). CI does not download external engines.
- **Testing security fixes:** All fixes should pass the C++ headless tests, Python stdlib checks, and CI workflow.
