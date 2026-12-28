#!/usr/bin/env python3
"""Oracle-Q labeling pipeline (M3): SF19 deep MultiPV + candidate probes + 5-piece Syzygy.

Reads positions JSONL produced by collect_positions.py and emits OracleCandidate v1
JSONL.gz with per-candidate oracle scores and by-opening-family train/val/test splits.

Parallelism uses independent Python subprocess shards (robust on Windows).
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import os
import shutil
import sys
import time
from pathlib import Path

HOME = Path(os.environ.get("MAXXEN_HOME", r"D:\MAXXENCHESS"))
SCRIPT_DIR = Path(__file__).resolve().parent
if (HOME / "tools" / "pylibs").is_dir():
    sys.path.insert(0, str(HOME / "tools" / "pylibs"))
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import chess  # noqa: E402
import chess.engine  # noqa: E402
import chess.syzygy  # noqa: E402

SF_EXE = Path(os.environ.get("MAXXEN_SF_EXE", str(HOME / "engines" / "stockfish-19" / "stockfish.exe")))
SYZYGY_DIR = Path(os.environ.get("MAXXEN_SYZYGY_DIR", str(HOME / "bench" / "syzygy")))
K_LOGISTIC = 0.00368208

_ENGINE = None
_TB = None


def expected_from_cp(cp: int) -> float:
    v = 1.0 / (1.0 + math.exp(-K_LOGISTIC * float(cp)))
    return max(0.0, min(1.0, v))


def split_for_family(family: str) -> str:
    b = hashlib.md5(family.encode("utf-8")).digest()[0] % 10
    if b <= 7:
        return "train"
    if b == 8:
        return "val"
    return "test"


def init_worker(syzygy_dir: str, threads: int, hash_mb: int, sf_exe: str | None = None):
    global _ENGINE, _TB
    exe_path = Path(sf_exe) if sf_exe else SF_EXE
    _ENGINE = chess.engine.SimpleEngine.popen_uci(str(exe_path))
    _ENGINE.configure({"Threads": threads, "Hash": hash_mb, "UCI_ShowWDL": True})
    _TB = None
    if syzygy_dir and Path(syzygy_dir).is_dir():
        try:
            _TB = chess.syzygy.open_tablebase(syzygy_dir)
        except Exception:
            _TB = None


def close_worker():
    global _ENGINE, _TB
    try:
        if _ENGINE is not None:
            _ENGINE.quit()
    except Exception:
        pass
    _ENGINE = None
    try:
        if _TB is not None:
            _TB.close()
    except Exception:
        pass
    _TB = None


def extract_wdl(info: dict, turn: chess.Color):
    w = info.get("wdl")
    if w is None:
        return None
    try:
        ww = w.pov(turn)
        win = getattr(ww, "win", getattr(ww, "wins", 0))
        draw = getattr(ww, "draw", getattr(ww, "draws", 0))
        loss = getattr(ww, "loss", getattr(ww, "losses", 0))
        return [win / 1000.0, draw / 1000.0, loss / 1000.0]
    except Exception:
        return None


def score_to_cp_mate(score_obj):
    if score_obj.is_mate():
        return None, int(score_obj.mate())
    cp = score_obj.score()
    return (int(cp) if cp is not None else 0), None


def probe_syzygy(board_after: chess.Board):
    if _TB is None:
        return None, None
    if len(board_after.piece_map()) > 5 or board_after.castling_rights:
        return None, None
    try:
        wdl_stm = _TB.probe_wdl(board_after)
        dtz_stm = _TB.probe_dtz(board_after)
        return -int(wdl_stm), (-int(dtz_stm) if dtz_stm is not None else None)
    except Exception:
        return None, None


def score_candidate_move(board: chess.Board, move: chess.Move, probe_depth: int):
    """Deep-probe one candidate move and return oracle scoring fields.

    Returns (oracle_cp, oracle_mate, oracle_exp, syz_wdl, syz_dtz, used_syzygy).
    """
    mover_color = board.turn
    b2 = board.copy(stack=False)
    b2.push(move)
    syz_wdl = None
    syz_dtz = None

    if b2.is_checkmate():
        return 30000, 1, 1.0, 2, 0, True
    if (
        b2.is_stalemate()
        or b2.is_insufficient_material()
        or b2.is_seventyfive_moves()
        or b2.is_fivefold_repetition()
    ):
        return 0, None, 0.5, 0, 0, True

    syz_wdl, syz_dtz = probe_syzygy(b2)
    pinfo = _ENGINE.analyse(b2, chess.engine.Limit(depth=probe_depth))
    if isinstance(pinfo, list):
        pinfo = pinfo[0]
    p_score = pinfo["score"].pov(mover_color)
    p_cp, p_mate = score_to_cp_mate(p_score)
    p_wdl = extract_wdl(pinfo, mover_color)

    if syz_wdl is not None:
        dtz_mag = min(abs(syz_dtz) if syz_dtz is not None else 0, 500)
        if syz_wdl == 2:
            oracle_exp = 1.0
            oracle_cp = 30000 - dtz_mag
        elif syz_wdl == 1:
            oracle_exp = 0.75
            oracle_cp = 10000 - dtz_mag
        elif syz_wdl == 0:
            oracle_exp = 0.5
            oracle_cp = 0
        elif syz_wdl == -1:
            oracle_exp = 0.25
            oracle_cp = -10000 + dtz_mag
        else:
            oracle_exp = 0.0
            oracle_cp = -30000 + dtz_mag
        oracle_mate = p_mate
        return oracle_cp, oracle_mate, oracle_exp, syz_wdl, syz_dtz, True

    oracle_mate = p_mate
    if p_mate is not None:
        if p_mate > 0:
            oracle_exp = 1.0
            oracle_cp = 30000 - min(abs(p_mate) * 100, 20000)
        else:
            oracle_exp = 0.0
            oracle_cp = -30000 + min(abs(p_mate) * 100, 20000)
    else:
        oracle_cp = int(p_cp) if p_cp is not None else 0
        if p_wdl is not None:
            oracle_exp = max(0.0, min(1.0, p_wdl[0] + 0.5 * p_wdl[1]))
        else:
            oracle_exp = expected_from_cp(oracle_cp)
    return oracle_cp, oracle_mate, oracle_exp, None, None, False


def label_one(rec: dict, sf_depth: int, probe_depth: int, multipv: int, max_candidates: int) -> dict:
    board = chess.Board(rec["fen"])
    mover_color = board.turn
    infos = _ENGINE.analyse(board, chess.engine.Limit(depth=sf_depth), multipv=multipv)
    if isinstance(infos, dict):
        infos = [infos]

    cands = []
    any_syzygy = False
    for info in infos[:max_candidates]:
        pv = info.get("pv") or []
        if not pv:
            continue
        move = pv[0]
        if move not in board.legal_moves:
            continue
        sf_score_pov = info["score"].pov(mover_color)
        sf_cp, sf_mate = score_to_cp_mate(sf_score_pov)
        sf_wdl = extract_wdl(info, mover_color)
        sf_rank = int(info.get("multipv", len(cands) + 1))
        sf_depth_actual = int(info.get("depth", sf_depth))
        pv_uci = [m.uci() for m in pv[:12]]

        oracle_cp, oracle_mate, oracle_exp, syz_wdl, syz_dtz, used_syz = score_candidate_move(
            board, move, probe_depth
        )
        if used_syz:
            any_syzygy = True

        cands.append({
            "move_uci": move.uci(),
            "in_sf": True,
            "sf_rank": sf_rank,
            "sf_cp": sf_cp,
            "sf_mate": sf_mate,
            "sf_depth": sf_depth_actual,
            "sf_pv": pv_uci,
            "sf_wdl": sf_wdl,
            "oracle_cp_mover": int(oracle_cp),
            "oracle_mate_mover": oracle_mate,
            "oracle_expected": round(float(oracle_exp), 6),
            "syzygy_wdl": syz_wdl,
            "syzygy_dtz": syz_dtz,
        })

    if not cands:
        return {"error": f"no candidates for {rec.get('position_id')}"}

    cands.sort(key=lambda c: (-c["oracle_expected"], -c["oracle_cp_mover"], c["sf_rank"], c["move_uci"]))
    best = cands[0]
    return {
        "schema_version": 1,
        "position_id": rec["position_id"],
        "game_id": rec["game_id"],
        "opening_family": rec["opening_family"],
        "ply": int(rec.get("ply", 0)),
        "fen": rec["fen"],
        "phase": rec.get("phase", "middlegame"),
        "split": split_for_family(rec["opening_family"]),
        "source": rec.get("source", ""),
        "oracle_best_move": best["move_uci"],
        "label_source": "sf19_deep+syzygy" if any_syzygy else "sf19_deep",
        "sf_label_depth": sf_depth,
        "probe_depth": probe_depth,
        "candidates": cands,
    }


def process_shard(positions: list[dict], args) -> tuple[list[dict], list[str]]:
    records: list[dict] = []
    errors: list[str] = []
    init_worker(args.syzygy_dir, args.sf_threads, args.sf_hash, getattr(args, "sf_exe", None))
    try:
        for idx, rec in enumerate(positions):
            try:
                out = label_one(rec, args.sf_depth, args.probe_depth, args.multipv, args.max_candidates)
                if "error" in out:
                    errors.append(out["error"])
                else:
                    records.append(out)
                if (idx + 1) % 25 == 0:
                    print(
                        f"oracle_label progress {idx + 1}/{len(positions)} labeled={len(records)} errors={len(errors)}",
                        file=sys.stderr,
                        flush=True,
                    )
            except Exception as exc:
                errors.append(f"{rec.get('position_id')}: {exc}")
    finally:
        close_worker()
    return records, errors


def write_gz(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8", compresslevel=6) as gz:
        for rec in records:
            gz.write(json.dumps(rec) + "\n")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--positions", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--sf-depth", type=int, default=14)
    ap.add_argument("--probe-depth", type=int, default=10)
    ap.add_argument("--multipv", type=int, default=5)
    ap.add_argument("--max-candidates", type=int, default=4)
    ap.add_argument("--syzygy-dir", default=str(SYZYGY_DIR))
    ap.add_argument("--sf-exe", default=str(SF_EXE))
    ap.add_argument("--max-positions", type=int, default=0)
    ap.add_argument("--sf-threads", type=int, default=1)
    ap.add_argument("--sf-hash", type=int, default=128)
    ap.add_argument("--shard-index", type=int, default=-1)
    ap.add_argument("--shard-count", type=int, default=0)
    args = ap.parse_args()

    positions = []
    with open(args.positions, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                positions.append(json.loads(line))
    if args.max_positions > 0:
        positions = positions[: args.max_positions]

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.time()

    # Worker shard mode
    if args.shard_count > 0 and args.shard_index >= 0:
        shard = [p for i, p in enumerate(positions) if i % args.shard_count == args.shard_index]
        records, errors = process_shard(shard, args)
        write_gz(out_path, records)
        summary = {"shard_index": args.shard_index, "labeled": len(records), "errors": len(errors), "out": str(out_path)}
        print(json.dumps(summary), flush=True)
        return 0 if records else 1

    workers = max(1, args.workers)
    records: list[dict] = []
    errors: list[str] = []
    if workers == 1 or len(positions) < workers * 2:
        records, errors = process_shard(positions, args)
        write_gz(out_path, records)
    else:
        parts_dir = out_path.parent / f"_parts_{out_path.stem}"
        if parts_dir.exists():
            shutil.rmtree(parts_dir)
        parts_dir.mkdir(parents=True, exist_ok=True)
        import subprocess

        procs = []
        part_files = []
        for i in range(workers):
            part = parts_dir / f"part_{i:03d}.jsonl.gz"
            part_files.append(part)
            cmd = [
                sys.executable, str(Path(__file__).resolve()),
                "--positions", args.positions, "--out", str(part),
                "--workers", "1", "--shard-index", str(i), "--shard-count", str(workers),
                "--sf-depth", str(args.sf_depth), "--probe-depth", str(args.probe_depth),
                "--multipv", str(args.multipv), "--max-candidates", str(args.max_candidates),
                "--syzygy-dir", args.syzygy_dir, "--sf-exe", args.sf_exe,
                "--max-positions", str(args.max_positions),
                "--sf-threads", str(args.sf_threads), "--sf-hash", str(args.sf_hash),
            ]
            procs.append(subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True))
        failed = False
        for i, p in enumerate(procs):
            out_s, err_s = p.communicate(timeout=1800)
            if p.returncode != 0:
                failed = True
                print(f"worker {i} failed rc={p.returncode}: {err_s[-1000:]}", flush=True)
            else:
                try:
                    s = json.loads(out_s.strip().splitlines()[-1])
                    errors.extend([f"worker{i}"] * s.get("errors", 0))
                except Exception:
                    pass
        if failed:
            return 1
        with gzip.open(out_path, "wt", encoding="utf-8", compresslevel=6) as gz:
            for pf in part_files:
                if pf.is_file():
                    with gzip.open(pf, "rt", encoding="utf-8") as pin:
                        for line in pin:
                            gz.write(line)
                            if line.strip():
                                records.append(json.loads(line))
        shutil.rmtree(parts_dir, ignore_errors=True)

    splits = {"train": 0, "val": 0, "test": 0}
    phases = {"opening": 0, "middlegame": 0, "endgame": 0, "tactical": 0}
    syz_used = 0
    for r in records:
        splits[r["split"]] = splits.get(r["split"], 0) + 1
        phases[r["phase"]] = phases.get(r["phase"], 0) + 1
        if "syzygy" in r["label_source"]:
            syz_used += 1
    summary = {
        "positions_in": len(positions),
        "labeled": len(records),
        "errors": len(errors),
        "splits": splits,
        "phases": phases,
        "syzygy_labeled": syz_used,
        "sf_depth": args.sf_depth,
        "probe_depth": args.probe_depth,
        "out": str(out_path),
        "elapsed_sec": round(time.time() - t0, 2),
    }
    print(json.dumps(summary, indent=2), flush=True)
    if errors:
        print("first_errors:", errors[:5], flush=True)
    return 0 if records else 1


if __name__ == "__main__":
    raise SystemExit(main())
