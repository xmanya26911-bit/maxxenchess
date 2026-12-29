#!/usr/bin/env python3
"""Generate config/baselines.lock by hashing pinned baseline artifacts on disk.

Run after installing pinned engine binaries, weights, opening book, and match harness.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path

D_ROOT = Path(r"D:\MAXXENCHESS")
LOCK_PATH = D_ROOT / "config" / "baselines.lock"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def artifact(role: str, rel_path: str) -> dict:
    p = D_ROOT / rel_path
    if not p.is_file():
        raise FileNotFoundError(f"Missing pinned artifact {role}: {p}")
    return {
        "role": role,
        "path": rel_path,
        "bytes": p.stat().st_size,
        "sha256": sha256_file(p),
    }


def main() -> int:
    arts = {
        "sf_bin": artifact("stockfish_binary", "engines/stockfish-19/stockfish.exe"),
        "sf_nnue": artifact("stockfish_nnue", "engines/stockfish-19/nn-1a298aa575a0.nnue"),
        "lc0_smoke_exe": artifact("lc0_smoke_binary", "engines/lc0/onnx-dml/lc0.exe"),
        "lc0_smoke_net": artifact("lc0_smoke_net", "engines/lc0/t1-256x10-distilled-swa-2432500.pb.gz"),
        "lc0_primary_net": artifact(
            "lc0_primary_net", "engines/lc0/BT4-1024x15x32h-swa-6147500-policytune-332.pb.gz"
        ),
        "book": artifact("opening_book", "bench/books/UHO_Lichess_4852_v1.epd"),
        "cutechess": artifact(
            "match_harness", "bench/cutechess/cutechess-1.5.1-win64/cutechess-cli.exe"
        ),
    }

    ranker_model = D_ROOT / "models" / "maxxen1.0.0.ranker"
    ranker_report_path = D_ROOT / "models" / "maxxen1.0.0.report.json"
    ranker_entry = {
        "model_file": "maxxen1.0.0.ranker",
        "schema_version": 1,
        "status": "pending-M4-training",
    }
    if ranker_model.is_file():
        ranker_entry = {
            "model_file": "maxxen1.0.0.ranker",
            "model_path": "models/maxxen1.0.0.ranker",
            "bytes": ranker_model.stat().st_size,
            "sha256": sha256_file(ranker_model),
            "schema_version": 2,
            "status": "M4-trained-local-SF14-Lc0T1",
            "training_dataset_id": "labeled-oracle-q-m4-seed-1000",
        }
        if ranker_report_path.is_file():
            rep = json.loads(ranker_report_path.read_text(encoding="utf-8"))
            ranker_entry["feature_version"] = rep.get("feature_version", 2)
            ranker_entry["feature_dim"] = rep.get("feature_dim")
            ranker_entry["hidden_dim"] = rep.get("hidden_dim")
            ranker_entry["val_metrics"] = rep.get("val_metrics")
            ranker_entry["test_metrics"] = rep.get("test_metrics")

    # M6 Profile B: GPU / deep-BT4 ranker (used by config/maxxen_gpu.toml only;
    # default CPU-T1 profile above stays M4 maxxen1.0.0.ranker).
    ranker_gpu_model = D_ROOT / "models" / "maxxen1.0.0.deep_bt4.ranker"
    ranker_gpu_report_path = D_ROOT / "models" / "maxxen1.0.0.deep_bt4.report.json"
    ranker_gpu_cfg_path = D_ROOT / "config" / "maxxen_gpu.toml"
    ranker_gpu_entry = None
    if ranker_gpu_model.is_file():
        ranker_gpu_entry = {
            "model_file": "maxxen1.0.0.deep_bt4.ranker",
            "model_path": "models/maxxen1.0.0.deep_bt4.ranker",
            "bytes": ranker_gpu_model.stat().st_size,
            "sha256": sha256_file(ranker_gpu_model),
            "schema_version": 2,
            "status": "M6-trained-deep-BT4-cuda-fp16",
            "training_dataset_id": "labeled-oracle-q-m6-m4run01-3000-bt4-deep+seed1000-bt4-deep",
            "config_profile": "config/maxxen_gpu.toml",
            "note": "GPU/CUDA cuda-fp16 BT4 deep-profile model; default CPU-T1 profile uses ranker (M4).",
        }
        if ranker_gpu_report_path.is_file():
            grep = json.loads(ranker_gpu_report_path.read_text(encoding="utf-8"))
            for key in (
                "feature_version",
                "feature_dim",
                "hidden_dim",
                "affine_calibration",
                "deep_bt4_metrics",
            ):
                if key in grep:
                    ranker_gpu_entry[key] = grep[key]
        arts["ranker_gpu_model"] = artifact("ranker_gpu_model", "models/maxxen1.0.0.deep_bt4.ranker")
    if ranker_gpu_cfg_path.is_file():
        arts["ranker_gpu_config"] = artifact("ranker_gpu_config", "config/maxxen_gpu.toml")

    lock = {
        "lock_version": 1,
        "locked_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "project": "MAXXEN 1.0.0",
        "closure": "M0 immutable baselines",
        "engines": {
            "stockfish": {
                "release_tag": "sf_19",
                "release_name": "Stockfish 19",
                "release_published_utc": "2026-09-05T08:33:17Z",
                "commit": "edb0d9db6731067ec50ce619ff372b463bc4dd5d",
                "binary_path": arts["sf_bin"]["path"],
                "binary_bytes": arts["sf_bin"]["bytes"],
                "binary_sha256": arts["sf_bin"]["sha256"],
                "upstream_asset": "stockfish-windows-x86-64-universal.zip",
                "upstream_asset_sha256": "3c8bf1f9ea66a09350a40df4f632288285ac206d99f33ab5842c408fc30b48a7",
                "nnue_file": "nn-1a298aa575a0.nnue",
                "nnue_path": arts["sf_nnue"]["path"],
                "nnue_bytes": arts["sf_nnue"]["bytes"],
                "nnue_sha256": arts["sf_nnue"]["sha256"],
                "nnue_architecture": "SFNNv16 (86896, 1024, 32, 32, 1)",
            },
            "lc0": {
                "pinned_commit": "fbe586b620f4658bbfafb65fc707fb15320125ff",
                "pinned_commit_date_utc": "2026-12-28T02:33:26Z",
                "pinned_commit_note": (
                    "Latest LeelaChessZero/lc0 master commit at lock time. "
                    "Primary CUDA SPRT baseline is built from source at this exact commit."
                ),
                "official_rc_tag": "v0.33.0-rc0",
                "official_rc_commit": "9f45ea446baf9ce55e299250cde3053b7e93a035",
                "official_stable_tag": "v0.32.1",
                "official_stable_commit": "fd71a2d921b689c5f479d3227c3806c8e272d9c5",
                "sprt_backend": "cuda-fp16",
                "minibatch_size": 16,
                "primary_net_file": "BT4-1024x15x32h-swa-6147500-policytune-332.pb.gz",
                "primary_net_path": arts["lc0_primary_net"]["path"],
                "primary_net_bytes": arts["lc0_primary_net"]["bytes"],
                "primary_net_sha256": arts["lc0_primary_net"]["sha256"],
                "primary_net_upstream_url": (
                    "https://storage.lczero.org/files/networks-contrib/"
                    "BT4-1024x15x32h-swa-6147500-policytune-332.pb.gz"
                ),
                "primary_net_mirror_url": (
                    "https://huggingface.co/notune/lc0-nets-backup/resolve/main/"
                    "BT4-1024x15x32h-swa-6147500-policytune-332.pb.gz"
                ),
                "primary_net_note": (
                    "Official bestnets page (updated 2026-10-09) states BT4-it332 is sent to "
                    "TCEC/CCC. Verified exact byte size, gzip CRC, and sampled middle 16 KiB "
                    "byte-range match against storage.lczero.org (other sampled ranges timed out "
                    "on slow official origin)."
                ),
                "smoke_net_file": "t1-256x10-distilled-swa-2432500.pb.gz",
                "smoke_net_path": arts["lc0_smoke_net"]["path"],
                "smoke_net_bytes": arts["lc0_smoke_net"]["bytes"],
                "smoke_net_sha256": arts["lc0_smoke_net"]["sha256"],
                "local_smoke_binary": {
                    "path": arts["lc0_smoke_exe"]["path"],
                    "bytes": arts["lc0_smoke_exe"]["bytes"],
                    "sha256": arts["lc0_smoke_exe"]["sha256"],
                    "release_tag": "v0.33.0-rc0",
                    "release_commit": "9f45ea446baf9ce55e299250cde3053b7e93a035",
                    "asset": "lc0-v0.33.0-rc0-windows-onnx-dml.zip",
                    "asset_sha256": "82eddf0be2f224ef71e7dc16a3604a427f9f1727d08a83ddb98c21871bd0eb27",
                    "smoke_args": ["--backend=onnx-cpu"],
                    "note": (
                        "Local Windows protocol smoke build only (no NVIDIA CUDA GPU on local host). "
                        "Primary SPRT CUDA baseline uses pinned master commit on Kaggle/Linux."
                    ),
                },
            },
        },
        "opening_book": {
            "file": "UHO_Lichess_4852_v1.epd",
            "path": arts["book"]["path"],
            "bytes": arts["book"]["bytes"],
            "positions": 2632036,
            "sha256": arts["book"]["sha256"],
            "upstream_asset": "UHO_Lichess_4852_v1.epd.zip",
            "upstream_asset_sha256": "4e298f11e8acfa106babe02968f2e61582145e7874c59284690b20b9650e0e07",
            "source": "https://github.com/official-stockfish/books",
        },
        "match_harness": {
            "name": "cutechess-cli",
            "version": "1.5.1",
            "path": arts["cutechess"]["path"],
            "bytes": arts["cutechess"]["bytes"],
            "sha256": arts["cutechess"]["sha256"],
            "release_zip": "cutechess-1.5.1-win64.zip",
            "release_zip_sha256": "048942ca3473db860cb914fe94108da37051f693f47e368688ec6ec450f924bc",
            "sprt_elo0": 0,
            "sprt_elo1": 10,
            "sprt_alpha": 0.05,
            "sprt_beta": 0.05,
        },
        "syzygy": {
            "pieces": 5,
            "status": "active",
            "path": "bench/syzygy",
            "file_count": 290,
            "total_bytes": 983957920,
            "manifest": "bench/syzygy/syzygy_345_manifest.json",
            "manifest_sha256": (
                sha256_file(D_ROOT / "bench/syzygy/syzygy_345_manifest.json")
                if (D_ROOT / "bench/syzygy/syzygy_345_manifest.json").is_file()
                else None
            ),
            "source": "https://tablebase.lichess.ovh/tables/standard/ (3-4-5-wdl + 3-4-5-dtz)",
        },
        "vendored": {
            "chess_library": {
                "repo": "Disservin/chess-library",
                "commit": "19b1ba5988df79135383892bd9c5131a7d2ce7b8",
                "path": "third_party/chess/chess.hpp",
                "sha256": (
                    sha256_file(D_ROOT / "third_party/chess/chess.hpp")
                    if (D_ROOT / "third_party/chess/chess.hpp").is_file()
                    else None
                ),
            },
            "fathom": {
                "repo": "jdart1/Fathom",
                "commit": "c9c6fef0dddc05d2e242c183acf5833149ab676d",
                "license": "MIT",
                "path": "third_party/fathom/src/tbprobe.c",
                "sha256": (
                    sha256_file(D_ROOT / "third_party/fathom/src/tbprobe.c")
                    if (D_ROOT / "third_party/fathom/src/tbprobe.c").is_file()
                    else None
                ),
                "header_sha256": (
                    sha256_file(D_ROOT / "third_party/fathom/src/tbprobe.h")
                    if (D_ROOT / "third_party/fathom/src/tbprobe.h").is_file()
                    else None
                ),
            },
        },
        "ranker": ranker_entry,
        **({"ranker_gpu": ranker_gpu_entry} if ranker_gpu_entry is not None else {}),
        "artifacts": list(arts.values()),
    }

    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    LOCK_PATH.write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
    print(f"WROTE {LOCK_PATH} artifacts={len(lock['artifacts'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
