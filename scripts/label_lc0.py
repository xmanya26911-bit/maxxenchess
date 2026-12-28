#!/usr/bin/env python3
"""Attach Lc0 MultiPV features and Lc0-only candidate oracle labels to SF-labeled shards.

Produces OracleCandidate records with both SF and Lc0 fields (v2 feature schema).
Works with local Windows onnx-cpu T1 smoke net or CUDA/BLAS Lc0 + BT4 on Linux/Kaggle.
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

HOME = Path(os.environ.get("MAXXEN_HOME", r"D:\MAXXENCHESS"))
SCRIPT_DIR = Path(__file__).resolve().parent
if (HOME / "tools" / "pylibs").is_dir():
    sys.path.insert(0, str(HOME / "tools" / "pylibs"))
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import chess  # noqa: E402
import oracle_label as ol  # noqa: E402


class Lc0Uci:
    def __init__(self, exe: str, extra_args: list[str], weights: str, threads: int,
                 minibatch: int):
        cmd = [exe] + extra_args
        if weights and not any(a.startswith("--weights") for a in extra_args):
            cmd.append(f"--weights={weights}")
        self.cmd = cmd
        self.p = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        self.q: queue.Queue[str] = queue.Queue()
        self.stderr_lines: list[str] = []
        threading.Thread(target=self._read_stdout, daemon=True).start()
        threading.Thread(target=self._read_stderr, daemon=True).start()

        self._send("uci")
        if not self._wait(lambda l: l == "uciok", 30):
            raise RuntimeError(f"Lc0 uciok timeout; stderr={self.stderr_lines[-10:]}")
        self._send(f"setoption name Threads value {threads}")
        if minibatch > 0:
            self._send(f"setoption name MinibatchSize value {minibatch}")
        self._send("setoption name UCI_ShowWDL value true")
        self._send("setoption name ScoreType value centipawn")
        self._send("isready")
        if not self._wait(lambda l: l == "readyok", 120):
            raise RuntimeError(f"Lc0 readyok timeout; stderr={self.stderr_lines[-10:]}")

    def _read_stdout(self):
        for line in self.p.stdout:
            self.q.put(line.rstrip("\r\n"))
        self.q.put("__EOF__")

    def _read_stderr(self):
        for line in self.p.stderr:
            self.stderr_lines.append(line.rstrip("\r\n"))

    def _send(self, line: str):
        self.p.stdin.write(line + "\n")
        self.p.stdin.flush()

    def _wait(self, pred, timeout: float) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                line = self.q.get(timeout=min(0.25, max(0.01, deadline - time.time())))
            except queue.Empty:
                if self.p.poll() is not None:
                    return False
                continue
            if line == "__EOF__":
                return False
            if pred(line):
                return True
        return False

    def close(self):
        try:
            self._send("quit")
        except Exception:
            pass
        try:
            self.p.wait(timeout=5)
        except Exception:
            self.p.kill()
            self.p.wait(timeout=5)

    def query(self, fen: str, multipv: int, movetime_ms: int, nodes: int) -> list[dict]:
        self._send(f"setoption name MultiPV value {max(1, multipv)}")
        self._send(f"position fen {fen}")
        if nodes > 0:
            self._send(f"go nodes {nodes}")
            timeout = max(120.0, (nodes / 2.0) + 60.0)
        else:
            self._send(f"go movetime {max(10, movetime_ms)}")
            timeout = max(60.0, movetime_ms / 1000.0 + 60.0)

        by_mpv: dict[int, dict] = {}
        deadline = time.time() + timeout
        got_best = False
        while time.time() < deadline:
            try:
                line = self.q.get(timeout=min(0.5, max(0.01, deadline - time.time())))
            except queue.Empty:
                if self.p.poll() is not None:
                    break
                continue
            if line == "__EOF__":
                break
            if line.startswith("bestmove"):
                got_best = True
                break
            if not line.startswith("info "):
                continue
            toks = line.split()
            mpv = 1
            depth = None
            node_count = 0
            cp = None
            mate = None
            wdl = None
            pv_moves: list[str] = []
            i = 1
            while i < len(toks):
                t = toks[i]
                if t == "string":
                    break
                if t == "multipv" and i + 1 < len(toks):
                    try:
                        mpv = int(toks[i + 1])
                    except ValueError:
                        pass
                    i += 2
                elif t == "depth" and i + 1 < len(toks):
                    try:
                        depth = int(toks[i + 1])
                    except ValueError:
                        pass
                    i += 2
                elif t == "nodes" and i + 1 < len(toks):
                    try:
                        node_count = int(toks[i + 1])
                    except ValueError:
                        pass
                    i += 2
                elif t == "score" and i + 2 < len(toks):
                    if toks[i + 1] == "cp":
                        try:
                            cp = int(toks[i + 2])
                        except ValueError:
                            pass
                    elif toks[i + 1] == "mate":
                        try:
                            mate = int(toks[i + 2])
                        except ValueError:
                            pass
                    i += 3
                elif t == "wdl" and i + 3 < len(toks):
                    try:
                        wv, dv, lv = float(toks[i + 1]), float(toks[i + 2]), float(toks[i + 3])
                        tot = wv + dv + lv
                        if tot > 1.5:
                            wv /= 1000.0
                            dv /= 1000.0
                            lv /= 1000.0
                        wdl = [wv, dv, lv]
                    except ValueError:
                        pass
                    i += 4
                elif t == "pv" and i + 1 < len(toks):
                    pv_moves = toks[i + 1 :]
                    break
                else:
                    i += 1
            if pv_moves:
                if mpv == 1 and i >= 0 and any(t == "score" for t in toks):
                    pass
                # Keep per-multipv line (prefer deeper / more nodes).
                prev = by_mpv.get(mpv)
                better = True
                if prev is not None:
                    prev_key = (prev["nodes"] or 0, prev["depth"] or 0)
                    new_key = (node_count or 0, depth or 0)
                    if new_key < prev_key and not (cp is not None or mate is not None):
                        better = False
                if better:
                    by_mpv[mpv] = {
                        "rank": mpv,
                        "move_uci": pv_moves[0],
                        "pv": pv_moves[:12],
                        "depth": depth,
                        "nodes": node_count,
                        "cp": cp,
                        "mate": mate,
                        "wdl": wdl,
                    }
        if not got_best and not by_mpv:
            raise RuntimeError(f"Lc0 query failed; stderr={self.stderr_lines[-10:]}")
        return [by_mpv[k] for k in sorted(by_mpv.keys())]


def attach_record(rec: dict, lc_cands: list[dict], probe_depth: int, lc0_meta: dict) -> dict:
    board = chess.Board(rec["fen"])
    lc_by_move = {c["move_uci"]: c for c in lc_cands}
    cands = rec["candidates"]
    seen = set()
    for c in cands:
        mv = c["move_uci"]
        seen.add(mv)
        c["in_sf"] = bool(c.get("in_sf", True))
        lc = lc_by_move.get(mv)
        if lc is not None:
            c["in_lc0"] = True
            c["lc0_rank"] = lc["rank"]
            c["lc0_cp"] = lc["cp"]
            c["lc0_mate"] = lc["mate"]
            c["lc0_wdl"] = lc["wdl"]
            c["lc0_visits"] = lc["nodes"]
            c["lc0_depth"] = lc["depth"]
            c["lc0_pv"] = lc["pv"]
        else:
            c["in_lc0"] = False
            c["lc0_rank"] = None
            c["lc0_cp"] = None
            c["lc0_mate"] = None
            c["lc0_wdl"] = None
            c["lc0_visits"] = None
            c["lc0_depth"] = None
            c["lc0_pv"] = None

    for lc in lc_cands:
        mv = lc["move_uci"]
        if mv in seen:
            continue
        try:
            move = chess.Move.from_uci(mv)
        except Exception:
            continue
        if move not in board.legal_moves:
            continue
        oracle_cp, oracle_mate, oracle_exp, syz_wdl, syz_dtz, used_syz = ol.score_candidate_move(
            board, move, probe_depth
        )
        cands.append({
            "move_uci": mv,
            "in_sf": False,
            "sf_rank": 99,
            "sf_cp": None,
            "sf_mate": None,
            "sf_depth": None,
            "sf_pv": None,
            "sf_wdl": None,
            "in_lc0": True,
            "lc0_rank": lc["rank"],
            "lc0_cp": lc["cp"],
            "lc0_mate": lc["mate"],
            "lc0_wdl": lc["wdl"],
            "lc0_visits": lc["nodes"],
            "lc0_depth": lc["depth"],
            "lc0_pv": lc["pv"],
            "oracle_cp_mover": int(oracle_cp),
            "oracle_mate_mover": oracle_mate,
            "oracle_expected": round(float(oracle_exp), 6),
            "syzygy_wdl": syz_wdl,
            "syzygy_dtz": syz_dtz,
        })
        seen.add(mv)
        if used_syz and "syzygy" not in rec.get("label_source", ""):
            rec["label_source"] = rec.get("label_source", "sf19_deep") + "+syzygy"

    cands.sort(key=lambda x: (-x["oracle_expected"], -x["oracle_cp_mover"],
                              int(x.get("sf_rank") or 99), x["move_uci"]))
    rec["candidates"] = cands
    rec["oracle_best_move"] = cands[0]["move_uci"]
    if "lc0" not in rec.get("label_source", ""):
        rec["label_source"] = rec.get("label_source", "sf19_deep") + "+lc0_worker"
    rec["lc0_info"] = lc0_meta
    return rec


def process_records(records: list[dict], args) -> tuple[list[dict], list[str]]:
    errors: list[str] = []
    out: list[dict] = []
    lc = None
    ol.init_worker(args.syzygy_dir, args.sf_threads, args.sf_hash, args.sf_exe)
    lc0_meta = {
        "backend_args": args.lc0_args.split(),
        "net": Path(args.lc0_weights).name,
        "multipv": args.lc0_multipv,
        "movetime_ms": args.lc0_movetime_ms,
        "nodes_limit": args.lc0_nodes,
    }
    try:
        lc = Lc0Uci(
            args.lc0_exe,
            args.lc0_args.split(),
            args.lc0_weights,
            args.lc0_threads,
            args.lc0_minibatch,
        )
        for i, rec in enumerate(records):
            try:
                lc_cands = lc.query(
                    rec["fen"], args.lc0_multipv, args.lc0_movetime_ms, args.lc0_nodes
                )
                probe_depth = int(rec.get("probe_depth", args.probe_depth))
                out.append(attach_record(rec, lc_cands, probe_depth, lc0_meta))
                if (i + 1) % 25 == 0:
                    print(f"label_lc0 progress {i + 1}/{len(records)}", file=sys.stderr, flush=True)
            except Exception as exc:
                errors.append(f"{rec.get('position_id')}: {exc}")
    finally:
        if lc is not None:
            lc.close()
        ol.close_worker()
    return out, errors


def write_gz(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8", compresslevel=6) as gz:
        for rec in records:
            gz.write(json.dumps(rec) + "\n")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--probe-depth", type=int, default=14)
    ap.add_argument("--syzygy-dir", default=str(ol.SYZYGY_DIR))
    ap.add_argument("--sf-exe", default=str(ol.SF_EXE))
    ap.add_argument("--sf-threads", type=int, default=1)
    ap.add_argument("--sf-hash", type=int, default=128)
    ap.add_argument("--lc0-exe", default=str(HOME / "engines" / "lc0" / "onnx-dml" / "lc0.exe"))
    ap.add_argument("--lc0-args", default="--backend=onnx-cpu")
    ap.add_argument("--lc0-weights", default=str(HOME / "engines" / "lc0" / "t1-256x10-distilled-swa-2432500.pb.gz"))
    ap.add_argument("--lc0-threads", type=int, default=1)
    ap.add_argument("--lc0-minibatch", type=int, default=1)
    ap.add_argument("--lc0-multipv", type=int, default=3)
    ap.add_argument("--lc0-movetime-ms", type=int, default=300)
    ap.add_argument("--lc0-nodes", type=int, default=0)
    ap.add_argument("--shard-index", type=int, default=-1)
    ap.add_argument("--shard-count", type=int, default=0)
    ap.add_argument("--worker-timeout", type=int, default=14400)
    args = ap.parse_args()

    records = []
    with gzip.open(args.inp, "rt", encoding="utf-8") if args.inp.endswith(".gz") else open(args.inp, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.time()

    if args.shard_count > 0 and args.shard_index >= 0:
        shard = [r for i, r in enumerate(records) if i % args.shard_count == args.shard_index]
        out, errors = process_records(shard, args)
        write_gz(out_path, out)
        print(json.dumps({"shard": args.shard_index, "labeled": len(out), "errors": len(errors)}), flush=True)
        return 0 if out else 1

    workers = max(1, args.workers)
    if workers == 1 or len(records) < workers * 2:
        out, errors = process_records(records, args)
        write_gz(out_path, out)
    else:
        parts_dir = out_path.parent / f"_lc0parts_{out_path.stem}"
        if parts_dir.exists():
            shutil.rmtree(parts_dir)
        parts_dir.mkdir(parents=True, exist_ok=True)
        procs = []
        part_files = []
        for i in range(workers):
            part = parts_dir / f"part_{i:03d}.jsonl.gz"
            part_files.append(part)
            cmd = [
                sys.executable, str(Path(__file__).resolve()),
                "--in", args.inp, "--out", str(part),
                "--workers", "1", "--shard-index", str(i), "--shard-count", str(workers),
                "--probe-depth", str(args.probe_depth), "--syzygy-dir", args.syzygy_dir,
                "--sf-exe", args.sf_exe,
                "--sf-threads", str(args.sf_threads), "--sf-hash", str(args.sf_hash),
                "--lc0-exe", args.lc0_exe, f"--lc0-args={args.lc0_args}",
                "--lc0-weights", args.lc0_weights, "--lc0-threads", str(args.lc0_threads),
                "--lc0-minibatch", str(args.lc0_minibatch), "--lc0-multipv", str(args.lc0_multipv),
                "--lc0-movetime-ms", str(args.lc0_movetime_ms), "--lc0-nodes", str(args.lc0_nodes),
            ]
            procs.append(subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=None, text=True))
        errors: list[str] = []
        out = []
        for i, p in enumerate(procs):
            so, _ = p.communicate(timeout=max(60, args.worker_timeout))
            if p.returncode != 0:
                errors.append(f"worker {i} rc={p.returncode}")
                print(f"worker {i} failed rc={p.returncode}", file=sys.stderr, flush=True)
        for pf in part_files:
            if pf.is_file():
                with gzip.open(pf, "rt", encoding="utf-8") as pin:
                    for line in pin:
                        if line.strip():
                            out.append(json.loads(line))
        write_gz(out_path, out)
        shutil.rmtree(parts_dir, ignore_errors=True)

    lc0_in = sum(1 for r in out for c in r["candidates"] if c.get("in_lc0"))
    lc0_only = sum(1 for r in out for c in r["candidates"] if c.get("in_lc0") and not c.get("in_sf"))
    summary = {
        "input": args.inp,
        "out": str(out_path),
        "records_in": len(records),
        "records_out": len(out),
        "errors": len(errors),
        "lc0_candidate_fields": lc0_in,
        "lc0_only_candidates_added": lc0_only,
        "lc0_args": args.lc0_args,
        "lc0_net": Path(args.lc0_weights).name,
        "lc0_multipv": args.lc0_multipv,
        "lc0_movetime_ms": args.lc0_movetime_ms,
        "lc0_nodes": args.lc0_nodes,
        "elapsed_sec": round(time.time() - t0, 2),
    }
    print(json.dumps(summary, indent=2), flush=True)
    if errors:
        print("first_errors:", errors[:3], flush=True)
    return 0 if out else 1


if __name__ == "__main__":
    raise SystemExit(main())
