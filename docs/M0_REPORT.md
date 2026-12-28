# M0 Report — Environment, Repo & Immutable Baselines Lock

**Milestone:** M0 (complete upon final `validate_m0.py` pass)
**Date (UTC):** 2026-12-28

---

## 1. Environment Reality & Toolchain (all on `D:`)

| Component | Result |
|---|---|
| Local host | Ryzen 5 5600GT (6C/12T, AVX2), 7.4 GB RAM, AMD Radeon iGPU (~512 MB shared, no CUDA) |
| `D:\MAXXENCHESS` | NTFS, 785.7 GB free; local execution environment + git repo (`main`) |
| `H:\MAXXENCHESS` | `FUSE-rclone` volume `HF STORAGE`; Windows logical disk reports placeholder ~1 PiB; **6.5 TB quota user-confirmed**; write/read/SHA-256 round-trip verified; raw upload ~6–9 MB/s |
| C++20 compiler | WinLibs MinGW-w64 `g++ 16.2.0` (`x86_64-ucrt-posix-seh`, Brecht Sanders r3) in `tools/mingw64` |
| Build tools | CMake `4.5.2` (`tools/cmake`), Ninja `1.13.2` (`tools/ninja`) |
| Other tools | Git, Python `3.12`, CuteChess CLI `1.5.1` (Qt 6.8.3) |

No system-wide installs were made; all portable tools live under `D:\MAXXENCHESS\tools`.

---

## 2. Immutable Baselines Locked (`config/baselines.lock`)

### Stockfish 19 (`sf_19`, commit `edb0d9db6731067ec50ce619ff372b463bc4dd5d`)
- Source asset: `stockfish-windows-x86-64-universal.zip` (81,431,614 B, SHA-256 `3c8bf1f9ea66a09350a40df4f632288285ac206d99f33ab5842c408fc30b48a7`)
- Binary: `engines/stockfish-19/stockfish.exe` (103,046,300 B, SHA-256 `45bc8e4969147db9c2eb533810637994619bff0eacc81ccfd9854394901bcbd0`)
- NNUE: `nn-1a298aa575a0.nnue` (98,511,183 B, SHA-256 `1a298aa575a085434d29027978dc36867fe9c5bcea9376654b7a8eba1e52dfc2`, SFNNv16 `(86896, 1024, 32, 32, 1)`)
- UCI handshake verified: `id name Stockfish 19`, `EvalFile default nn-1a298aa575a0.nnue`, NNUE loads successfully.

### Leela Chess Zero (Lc0)
- **Primary SPRT CUDA baseline commit:** `fbe586b620f4658bbfafb65fc707fb15320125ff` (latest `LeelaChessZero/lc0` master as of 2026-12-28T02:33:26Z). To be compiled from source at this exact commit for Kaggle/CUDA SPRT runs (M1/M2).
- **Official RC reference:** `v0.33.0-rc0` (`9f45ea446baf9ce55e299250cde3053b7e93a035`); stable latest `v0.32.1` (`fd71a2d921b689c5f479d3227c3806c8e272d9c5`).
- **Primary strongest net (BT4-it332):** `BT4-1024x15x32h-swa-6147500-policytune-332.pb.gz` (382,645,315 B, SHA-256 `e6ada9d6c4a769bfab3aa0848d82caeb809aa45f83e6c605fc58a31d21bdd618`). Official bestnets page (updated 2026-10-09) states BT4-it332 is sent to TCEC/CCC. Downloaded via Hugging Face mirror `notune/lc0-nets-backup` after official `storage.lczero.org` proved severely throttled; verified exact byte size, full gzip CRC integrity (`382,616,086` B uncompressed payload), and middle 16 KiB byte-range match against `storage.lczero.org` (first/third sampled ranges timed out on slow official origin). Not locally load-tested due to 7.4 GB RAM / no CUDA; to be validated on Kaggle GPU in M1/M2.
- **Local Windows smoke build:** `engines/lc0/onnx-dml/lc0.exe` from `lc0-v0.33.0-rc0-windows-onnx-dml.zip` (SHA-256 `82eddf0be2f224ef71e7dc16a3604a427f9f1727d08a83ddb98c21871bd0eb27`; exe SHA-256 `c074d3acf77f1f38da204984df869c2eda426670141bf3779c59d86c398b60e4`).
- **Smoke net (T1 transformer):** `engines/lc0/t1-256x10-distilled-swa-2432500.pb.gz` (37,118,673 B, SHA-256 `bc27a6cae8ad36f2b9a80a6ad9dabb0d6fda25b1e7f481a79bc359e14f563406`).
- Local UCI handshake verified with `--backend=onnx-cpu --weights=<T1 net>` -> `uciok` + `readyok`.

### Opening Book & Match Harness
- **Book:** `bench/books/UHO_Lichess_4852_v1.epd` (174,889,110 B, 2,632,036 positions, SHA-256 `7a7f6470615a69c6cf23d565417701d38732876f480af90d67b42abade35644a`), from `official-stockfish/books` (`UHO_Lichess_4852_v1.epd.zip` SHA-256 `4e298f11e8acfa106babe02968f2e61582145e7874c59284690b20b9650e0e07`).
- **Match harness:** CuteChess CLI `1.5.1` (`bench/cutechess/cutechess-1.5.1-win64/cutechess-cli.exe`, SHA-256 `8889f9582dc688c567704cf083f6025baf77f791cde903698c70b3420caf5d7e`).
- **Smoke match:** 2 games (`tc=1+0.01s`, `dev_16.epd` first 16 UHO positions, SF19_A vs SF19_B) completed cleanly with PGN `bench/results/m0_smoke.pgn` (results 1-0, 1-0).

### Deferred (by plan)
- 5-piece Syzygy tablebases (`bench/syzygy`) — download/verify in M2.
- `MaxxenRanker` (`models/maxxen1.0.0.ranker`) — trained in M4.

---

## 3. C++20 Scaffold & Validators

- `CMakeLists.txt` + `src/main.cpp` build a static C++20 UCI M0 skeleton (`build/maxxen-1.0.0.exe`, 2,768,533 B) responding to `uci` and `isready` (`uciok` / `readyok`).
- `scripts/env.ps1` adds portable CMake/Ninja/GCC to PATH per shell.
- `scripts/lake_sync.py` copies local files to `H:\MAXXENCHESS`, verifies local vs remote SHA-256 (including post-rename readback), and writes manifest JSON.
- `scripts/parallel_download.py` supports resumable parallel HTTP Range downloads (used to finish GCC 16.2.0 and future large assets).
- `scripts/lock_baselines.py` regenerates `config/baselines.lock` from on-disk hashes.
- `scripts/validate_m0.py` validates toolchain, lockfile hashes, UCI handshakes (Maxxen stub, SF19, Lc0), and all `H:` manifests; must report `VERDICT: PASS`.

---

## 4. Data Lake (`H:\MAXXENCHESS`)

Directory tree created: `manifests/`, `schemas/`, `raw/{engines,books,pgns,tools,config}/`, `labeled/{sf19_evals,lc0_evals,oracle_q}/`, `disagreements/`, `games/`, `sprt/`, `models/{checkpoints,releases}/`.

Synced with verified SHA-256 manifests (all read-back verified):
- `schemas/candidate_record_v1.json`, `schemas/manifest_v1.json`
- `raw/engines/stockfish-19/{stockfish-windows-x86-64-universal.zip, nn-1a298aa575a0.nnue}`
- `raw/engines/lc0/{lc0-v0.33.0-rc0-windows-onnx-dml.zip, lc0-v0.33.0-rc0-windows-cpu-dnnl.zip, BT4-1024x15x32h-swa-6147500-policytune-332.pb.gz, t1-256x10-distilled-swa-2432500.pb.gz}`
- `raw/books/UHO_Lichess_4852_v1.epd.zip`
- `raw/tools/{cutechess-1.5.1-win64.zip, cmake-4.5.2-windows-x86_64.zip, ninja-win.zip, winlibs-gcc-16.2.0.zip}`
- `raw/config/baselines.lock`
- `sprt/m0/m0_smoke.pgn`

---

## 5. Git Status

- Local git initialized on `main`; M0 commit `066bc63` pushed to public GitHub repository `https://github.com/xmanya26911-bit/maxxenchess` (initial empty-repo commit `d53f54e` preserved as parent).
- GitHub, Kaggle (`maxxenchess`), Hugging Face (`maxxenai`, token `MAXXENSTORAGETOKENS`), and HF S3 endpoint (`https://maxxenai.s3.hf.co`, buckets `STORAGE`, `database`) verified operational. Tokens stored outside the repo (`~/.maxxen_secrets`, `~/.kaggle`, `~/.cache/huggingface`), never committed.
