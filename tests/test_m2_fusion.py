#!/usr/bin/env python3
"""M2 acceptance tests for MAXXEN 1.0.0 Level 2 fusion layer.

Tests:
  1. C++ unit tests for fusion logic (normalization, routing, safety floor, determinism)
  2. Live parallel SF19 + Lc0 hybrid search with CandidateRecord v1 JSONL logging
  3. SF19-only SPRT smoke match in CuteChess vs Stockfish 19
  4. Schema validation + gzipped shard staging to H:\\MAXXENCHESS\\disagreements + manifests
"""
from __future__ import annotations

import gzip
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

HOME = Path(r"D:\MAXXENCHESS")
EXE = HOME / "build" / "maxxen-1.0.0.exe"
FUSION_TEST_EXE = HOME / "build" / "maxxen_fusion_tests.exe"
CONFIG = HOME / "config" / "maxxen.toml"
SF_EXE = HOME / "engines" / "stockfish-19" / "stockfish.exe"
CUTECHESS = HOME / "bench" / "cutechess" / "cutechess-1.5.1-win64" / "cutechess-cli.exe"
BOOK_DEV = HOME / "bench" / "books" / "dev_16.epd"
LAKE_SYNC = HOME / "scripts" / "lake_sync.py"
SCHEMA_VALIDATOR = HOME / "scripts" / "validate_candidate_record.py"

sys.path.insert(0, str(HOME / "scripts"))
import validate_candidate_record as vcr  # noqa: E402

MOVE_RE = re.compile(r"^[a-h][1-8][a-h][1-8][qrbn]?$")


class EngineProc:
    def __init__(self, args: list[str] | None = None):
        cmd = [str(EXE)] + (args or [])
        self.proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            cwd=str(HOME),
        )
        self.q: queue.Queue[str] = queue.Queue()
        self.stderr_lines: list[str] = []
        threading.Thread(target=self._read_stdout, daemon=True).start()
        threading.Thread(target=self._read_stderr, daemon=True).start()

    def _read_stdout(self) -> None:
        assert self.proc.stdout is not None
        for line in self.proc.stdout:
            self.q.put(line.rstrip("\r\n"))
        self.q.put("__EOF__")

    def _read_stderr(self) -> None:
        assert self.proc.stderr is not None
        for line in self.proc.stderr:
            self.stderr_lines.append(line.rstrip("\r\n"))

    def send(self, line: str) -> None:
        assert self.proc.stdin is not None
        self.proc.stdin.write(line + "\n")
        self.proc.stdin.flush()

    def read_until(self, predicate, timeout: float = 30.0) -> tuple[bool, list[str]]:
        lines: list[str] = []
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                line = self.q.get(timeout=min(0.2, max(0.01, deadline - time.time())))
            except queue.Empty:
                if self.proc.poll() is not None:
                    break
                continue
            lines.append(line)
            if line == "__EOF__":
                return False, lines
            if predicate(line):
                return True, lines
        return False, lines

    def wait_bestmove(self, timeout: float = 30.0) -> tuple[bool, str, list[str]]:
        ok, lines = self.read_until(lambda l: l.startswith("bestmove "), timeout=timeout)
        if not ok:
            return False, "", lines
        parts = lines[-1].split()
        return True, (parts[1] if len(parts) > 1 else ""), lines

    def close(self) -> None:
        try:
            self.send("quit")
        except Exception:
            pass
        try:
            self.proc.wait(timeout=5)
        except Exception:
            self.proc.kill()
            self.proc.wait(timeout=5)


def assert_legal_move(move: str) -> None:
    assert move and move != "0000" and MOVE_RE.match(move), f"invalid bestmove {move!r}"


def test_1_fusion_unit() -> None:
    assert FUSION_TEST_EXE.is_file(), f"missing {FUSION_TEST_EXE}"
    r = subprocess.run([str(FUSION_TEST_EXE)], capture_output=True, text=True, timeout=30)
    out = (r.stdout or "") + (r.stderr or "")
    assert r.returncode == 0 and "FUSION_UNIT_TESTS_PASS" in out, f"fusion unit failed: {out}"
    print("  fusion C++ unit tests: FUSION_UNIT_TESTS_PASS")


def test_2_hybrid_search_and_logs() -> tuple[Path, int]:
    tmp_cfg = HOME / "config" / "_test_m2_hybrid.toml"
    test_stage = HOME / "stage" / "m2_hybrid_test"
    if test_stage.exists():
        shutil.rmtree(test_stage)

    txt = CONFIG.read_text(encoding="utf-8")
    txt = txt.replace('stage_dir = "stage"', 'stage_dir = "stage/m2_hybrid_test"')
    txt = txt.replace("log_all = false", "log_all = true")
    tmp_cfg.write_text(txt, encoding="utf-8")

    eng = EngineProc(["--config", str(tmp_cfg)])
    try:
        eng.send("uci")
        ok, lines = eng.read_until(lambda l: l == "uciok", timeout=10)
        assert ok and any("option name FusionMode type combo default hybrid" in l for l in lines), f"uci options: {lines[-5:]}"

        eng.send("isready")
        ok, lines = eng.read_until(lambda l: l == "readyok", timeout=120)
        assert ok, f"isready failed: {lines[-5:]} stderr={eng.stderr_lines[-5:]}"

        eng.send("ucinewgame")

        # Position 1: startpos (opening).
        eng.send("position startpos")
        t0 = time.time()
        eng.send("go movetime 500")
        ok, mv1, lines1 = eng.wait_bestmove(timeout=40)
        assert ok, f"hybrid startpos search failed: {lines1[-10:]} stderr={eng.stderr_lines[-10:]}"
        assert_legal_move(mv1)
        info1 = [l for l in lines1 if "info string maxxen" in l]
        assert info1, f"missing maxxen info string: {lines1[-5:]}"
        assert "mode=hybrid" in info1[-1] and "mode=level2" in info1[-1] and "class=opening" in info1[-1], f"bad telemetry: {info1[-1]}"
        print(f"  hybrid startpos move={mv1} ({time.time()-t0:.2f}s): {info1[-1]}")

        # Position 2: Ruy Lopez after 3...a6 (ply 6, opening).
        eng.send("position startpos moves e2e4 e7e5 g1f3 b8c6 f1b5 a7a6")
        t1 = time.time()
        eng.send("go movetime 500")
        ok, mv2, lines2 = eng.wait_bestmove(timeout=40)
        assert ok, f"hybrid ruy lopez search failed: {lines2[-10:]}"
        assert_legal_move(mv2)
        info2 = [l for l in lines2 if "info string maxxen" in l]
        assert info2 and "mode=level2" in info2[-1], f"bad telemetry: {info2[-3:]}"
        print(f"  hybrid ruy-lopez move={mv2} ({time.time()-t1:.2f}s): {info2[-1]}")

        # Position 3: mate-in-1 position -> tactical routing.
        eng.send("position fen 7k/5Q2/6K1/8/8/8/8/8 w - - 0 1")
        t2 = time.time()
        eng.send("go movetime 500")
        ok, mv3, lines3 = eng.wait_bestmove(timeout=40)
        assert ok, f"hybrid tactical search failed: {lines3[-10:]}"
        assert_legal_move(mv3)
        info3 = [l for l in lines3 if "info string maxxen" in l]
        assert info3 and "class=tactical" in info3[-1], f"expected class=tactical: {info3[-3:]}"
        print(f"  hybrid tactical move={mv3} ({time.time()-t2:.2f}s): {info3[-1]}")
    finally:
        eng.close()
        if eng.stderr_lines:
            print("  maxxen stderr (last 8):")
            for l in eng.stderr_lines[-8:]:
                print("   ", l)

    log_dir = test_stage / "disagreements"
    logs = sorted(log_dir.glob("hybrid_*.jsonl"))
    assert logs, f"no hybrid log recorded in {log_dir}"
    log_file = logs[-1]

    r = subprocess.run([sys.executable, str(SCHEMA_VALIDATOR), str(log_file)], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0 and "VERDICT: PASS" in r.stdout, f"schema validation failed: {r.stdout}\n{r.stderr}"
    print(f"  schema validator: {r.stdout.strip().splitlines()[-2]}")

    schema = json.loads((HOME / "schemas" / "candidate_record_v1.json").read_text(encoding="utf-8"))
    records = [json.loads(line) for line in log_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(records) == 3, f"expected 3 log records, got {len(records)}"
    for rec in records:
        errs = vcr.validate_record(rec, schema)
        assert not errs, f"record schema errors: {errs}"
        assert rec["schema_version"] == 1
        assert len(rec["engine_lock_hash"]) == 64, "engine_lock_hash missing/short"
        has_sf = any(c["sf19_rank"] is not None for c in rec["candidates"])
        has_lc0 = any(c["lc0_rank"] is not None for c in rec["candidates"])
        assert has_sf and has_lc0, f"record missing sf/lc0 candidates: {rec['record_id']}"

    assert records[0]["ply"] == 0 and records[0]["fen"].startswith(
        "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
    ), f"bad startpos record: {records[0]['fen']}"
    assert records[1]["ply"] == 6 and records[1]["fen"].startswith(
        "r1bqkbnr/1ppp1ppp/p1n5/1B2p3/4P3/5N2/PPPP1PPP/RNBQK2R w KQkq -"
    ), f"bad ruy lopez record: {records[1]['fen']}"
    assert records[2]["phase"] == "tactical", f"tactical record phase wrong: {records[2]['phase']}"
    has_disagree = any(rec["is_disagreement"] for rec in records)
    print(f"  log records validated: {len(records)}, disagreement_present={has_disagree}")
    tmp_cfg.unlink(missing_ok=True)
    return log_file, len(records)


def test_3_sf_only_sprt() -> Path:
    pgn = HOME / "bench" / "results" / "m2_sf_only_sprt.pgn"
    pgn.unlink(missing_ok=True)
    cmd = [
        str(CUTECHESS),
        "-engine", f"cmd={EXE}", f"dir={EXE.parent}", "name=Maxxen",
        "option.FusionMode=stockfish_only",
        "-engine", f"cmd={SF_EXE}", f"dir={SF_EXE.parent}", "name=Stockfish19",
        "option.Threads=2", "option.Hash=128",
        "-each", "proto=uci", "tc=2+0.02",
        "-games", "2", "-repeat",
        "-openings", f"file={BOOK_DEV}", "format=epd", "order=sequential",
        "-sprt", "elo0=0", "elo1=10", "alpha=0.05", "beta=0.05",
        "-pgnout", str(pgn),
    ]
    t0 = time.time()
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    out = (r.stdout or "") + "\n" + (r.stderr or "")
    assert r.returncode == 0 and "Finished match" in out and "SPRT" in out, f"CuteChess SPRT smoke failed:\n{out[-2000:]}"
    assert "Could not initialize" not in out, f"engine init failed:\n{out[-1200:]}"
    assert pgn.is_file(), "PGN missing"
    pgn_text = pgn.read_text(encoding="utf-8", errors="replace")
    games = pgn_text.count("[Event ")
    results = re.findall(r'\[Result "([^"]+)"\]', pgn_text)
    assert games == 2 and len(results) == 2 and all(rr in ("1-0", "0-1", "1/2-1/2") for rr in results), f"bad pgn games={games} results={results}"
    print(f"  CuteChess SF19-only SPRT smoke ok in {time.time()-t0:.1f}s results={results}")
    return pgn


def stage_and_verify(src: Path, rel_dst: str, dataset_id: str, tier: str, record_count: int | None = None) -> None:
    cmd = [sys.executable, str(LAKE_SYNC), "--src", str(src), "--relative-dst", rel_dst,
           "--dataset-id", dataset_id, "--tier", tier, "--schema-version", "1"]
    if record_count is not None:
        cmd += ["--record-count", str(record_count)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0 and "OK   manifest=" in r.stdout, f"lake_sync failed for {dataset_id}:\n{r.stdout}\n{r.stderr}"
    manifest = Path(r"H:\MAXXENCHESS\manifests") / f"{dataset_id}.json"
    r2 = subprocess.run([sys.executable, str(LAKE_SYNC), "--verify-manifest", str(manifest)], capture_output=True, text=True, timeout=120)
    assert r2.returncode == 0 and "OK  " in r2.stdout, f"verify_manifest failed for {dataset_id}:\n{r2.stdout}\n{r2.stderr}"
    print(f"  staged+verified {rel_dst} manifest={manifest.name} sha256_ok=True")


def main() -> int:
    print("[1/4] fusion unit tests")
    test_1_fusion_unit()

    print("[2/4] live hybrid parallel search + CandidateRecord v1 logging")
    log_file, n_records = test_2_hybrid_search_and_logs()

    print("[3/4] SF19-only SPRT smoke match in CuteChess")
    pgn = test_3_sf_only_sprt()

    print("[4/4] validate + stage gzipped disagreement shard and SPRT PGN to H:")
    shard_dir = HOME / "stage" / "disagreements"
    shard_dir.mkdir(parents=True, exist_ok=True)
    shard = shard_dir / "m2_hybrid_sample.jsonl.gz"
    raw = log_file.read_bytes()
    shard.write_bytes(gzip.compress(raw, mtime=0))
    stage_and_verify(shard, "disagreements/m2/m2_hybrid_sample_20261228.jsonl.gz", "m2-hybrid-sample", "disagreements", record_count=n_records)
    stage_and_verify(pgn, "sprt/m2/m2_sf_only_sprt.pgn", "m2-sf-only-sprt", "sprt")

    print("\nVERDICT: PASS")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except AssertionError as e:
        print(f"\nVERDICT: FAIL -- {e}")
        raise SystemExit(1)
