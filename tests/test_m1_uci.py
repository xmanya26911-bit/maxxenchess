#!/usr/bin/env python3
"""M1 acceptance tests for MAXXEN 1.0.0 Level 1 C++20 orchestrator.

Tests:
  1. UCI handshake and options (both SF19 + Lc0 start and become ready)
  2. Stockfish primary search (depth-limited legal bestmove)
  3. stop command during infinite search
  4. PrimaryEngine swap via UCI option -> Lc0 search -> back to Stockfish
  5. Crash recovery: kill primary Stockfish mid-search -> fallback Lc0 bestmove -> primary auto-restart
  6. Config-driven engine swap without rebuild (alternate SF path + primary=lc0 via --config)
  7. CuteChess 2-game match vs Stockfish 19 (legal game completion & PGN)
"""
from __future__ import annotations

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
CONFIG = HOME / "config" / "maxxen.toml"
SF_EXE = HOME / "engines" / "stockfish-19" / "stockfish.exe"
SF_ALT = HOME / "engines" / "stockfish-19" / "stockfish-alt.exe"
CUTECHESS = HOME / "bench" / "cutechess" / "cutechess-1.5.1-win64" / "cutechess-cli.exe"
BOOK_DEV = HOME / "bench" / "books" / "dev_16.epd"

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
        self._stdout_t = threading.Thread(target=self._read_stdout, daemon=True)
        self._stderr_t = threading.Thread(target=self._read_stderr, daemon=True)
        self._stdout_t.start()
        self._stderr_t.start()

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
        collected: list[str] = []
        deadline = time.time() + timeout
        while time.time() < deadline:
            remaining = max(0.01, deadline - time.time())
            try:
                line = self.q.get(timeout=min(0.2, remaining))
            except queue.Empty:
                if self.proc.poll() is not None:
                    break
                continue
            collected.append(line)
            if line == "__EOF__":
                return False, collected
            if predicate(line):
                return True, collected
        return False, collected

    def wait_bestmove(self, timeout: float = 30.0) -> tuple[bool, str, list[str]]:
        ok, lines = self.read_until(lambda l: l.startswith("bestmove "), timeout=timeout)
        if not ok:
            return False, "", lines
        last = lines[-1]
        parts = last.split()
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
    assert move and move != "0000", f"invalid bestmove {move!r}"
    assert MOVE_RE.match(move), f"malformed move {move!r}"


def get_child_processes(parent_pid: int) -> list[dict]:
    ps = (
        f"Get-CimInstance Win32_Process -Filter 'ParentProcessId={parent_pid}' | "
        "Select-Object ProcessId,Name,CommandLine | ConvertTo-Json"
    )
    r = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps],
        capture_output=True,
        text=True,
        timeout=15,
    )
    txt = r.stdout.strip()
    if not txt:
        return []
    data = json.loads(txt)
    if isinstance(data, dict):
        return [data]
    return data


def test_1_handshake(eng: EngineProc) -> None:
    eng.send("uci")
    ok, lines = eng.read_until(lambda l: l == "uciok", timeout=10)
    assert ok and any("id name MAXXEN 1.0.0" in l for l in lines), f"uci handshake failed: {lines[-5:]}"
    assert any("option name PrimaryEngine" in l for l in lines), "missing PrimaryEngine option"
    assert any("option name FusionMode" in l for l in lines), "missing FusionMode option"
    assert any("option name StockfishPath" in l for l in lines), "missing StockfishPath option"
    assert any("option name Lc0Path" in l for l in lines), "missing Lc0Path option"

    # M1 regression checks explicitly exercise Level 1 single-engine mode.
    eng.send("setoption name FusionMode value single")
    t0 = time.time()
    eng.send("isready")
    ok, lines = eng.read_until(lambda l: l == "readyok", timeout=90)
    dt = time.time() - t0
    assert ok, f"isready failed/timed out: {lines[-5:]} stderr={eng.stderr_lines[-5:]}"
    print(f"  handshake isready readyok in {dt:.2f}s")


def test_2_stockfish_search(eng: EngineProc) -> None:
    eng.send("ucinewgame")
    eng.send("position startpos")
    t0 = time.time()
    eng.send("go depth 8")
    ok, move, lines = eng.wait_bestmove(timeout=30)
    assert ok, f"no bestmove from stockfish: {lines[-5:]}"
    assert_legal_move(move)
    assert any("engine=stockfish" in l and "fallback=0" in l for l in lines), f"expected stockfish info line: {lines[-5:]}"
    print(f"  stockfish depth 8 bestmove={move} in {time.time()-t0:.2f}s")


def test_3_stop_infinite(eng: EngineProc) -> None:
    eng.send("position startpos")
    eng.send("go infinite")
    time.sleep(0.4)
    t0 = time.time()
    eng.send("stop")
    ok, move, lines = eng.wait_bestmove(timeout=10)
    assert ok, f"stop did not yield bestmove: {lines[-5:]}"
    assert_legal_move(move)
    print(f"  stop infinite bestmove={move} in {time.time()-t0:.2f}s")


def test_4_primary_swap(eng: EngineProc) -> None:
    eng.send("setoption name PrimaryEngine value lc0")
    eng.send("isready")
    ok, lines = eng.read_until(lambda l: l == "readyok", timeout=30)
    assert ok, f"isready after lc0 swap failed: {lines[-5:]}"
    eng.send("position startpos")
    t0 = time.time()
    eng.send("go movetime 300")
    ok, move, lines = eng.wait_bestmove(timeout=30)
    assert ok, f"lc0 search failed: {lines[-5:]} stderr={eng.stderr_lines[-5:]}"
    assert_legal_move(move)
    assert any("engine=lc0" in l for l in lines), f"expected engine=lc0 info line: {lines[-5:]}"
    print(f"  lc0 primary movetime 300 bestmove={move} in {time.time()-t0:.2f}s")

    eng.send("setoption name PrimaryEngine value stockfish")
    eng.send("isready")
    ok, lines = eng.read_until(lambda l: l == "readyok", timeout=30)
    assert ok
    eng.send("position startpos")
    eng.send("go depth 6")
    ok, move, lines = eng.wait_bestmove(timeout=20)
    assert ok and any("engine=stockfish" in l for l in lines), f"stockfish restore failed: {lines[-5:]}"
    assert_legal_move(move)
    print(f"  restored stockfish bestmove={move}")


def test_5_crash_recovery(eng: EngineProc) -> None:
    # Ensure stockfish primary is active.
    eng.send("setoption name PrimaryEngine value stockfish")
    eng.send("isready")
    ok, _ = eng.read_until(lambda l: l == "readyok", timeout=30)
    assert ok

    children = get_child_processes(eng.proc.pid)
    sf_children = [c for c in children if "stockfish" in (c.get("Name") or "").lower() or "stockfish" in (c.get("CommandLine") or "").lower()]
    assert sf_children, f"no stockfish child found among {children}"
    sf_pid = int(sf_children[0]["ProcessId"])
    print(f"  killing stockfish child pid={sf_pid}")

    eng.send("position startpos")
    eng.send("go movetime 2500")
    time.sleep(0.4)
    subprocess.run(["taskkill", "/F", "/PID", str(sf_pid)], capture_output=True, text=True, timeout=10)

    t0 = time.time()
    ok, move, lines = eng.wait_bestmove(timeout=30)
    assert ok, f"no fallback bestmove after crash: {lines[-10:]} stderr={eng.stderr_lines[-10:]}"
    assert_legal_move(move)
    assert any("engine=lc0" in l and "fallback=1" in l for l in lines), f"expected fallback lc0 info: {lines[-5:]}"
    print(f"  crash fallback bestmove={move} in {time.time()-t0:.2f}s")

    # Next search should lazily restart Stockfish and use it as primary again.
    eng.send("position startpos")
    t1 = time.time()
    eng.send("go depth 6")
    ok, move2, lines2 = eng.wait_bestmove(timeout=30)
    assert ok, f"post-crash stockfish restart search failed: {lines2[-10:]} stderr={eng.stderr_lines[-10:]}"
    assert_legal_move(move2)
    assert any("engine=stockfish" in l and "fallback=0" in l for l in lines2), f"expected restarted stockfish info: {lines2[-5:]}"
    print(f"  post-crash stockfish restarted bestmove={move2} in {time.time()-t1:.2f}s")


def test_6_config_engine_swap() -> None:
    shutil.copy2(SF_EXE, SF_ALT)
    tmp_cfg = HOME / "config" / "_test_swap.toml"
    txt = CONFIG.read_text(encoding="utf-8")
    txt = txt.replace('primary = "stockfish"', 'primary = "lc0"')
    txt = txt.replace('path = "engines/stockfish-19/stockfish.exe"', 'path = "engines/stockfish-19/stockfish-alt.exe"')
    tmp_cfg.write_text(txt, encoding="utf-8")

    alt = EngineProc(["--config", str(tmp_cfg)])
    try:
        alt.send("uci")
        ok, lines = alt.read_until(lambda l: l == "uciok", timeout=10)
        assert ok, f"alt config uciok failed: {lines[-5:]}"
        assert any('option name PrimaryEngine type combo default lc0' in l for l in lines), "default primary not lc0"
        assert any("stockfish-alt.exe" in l for l in lines), "StockfishPath did not reflect alt exe"
        alt.send("setoption name FusionMode value single")
        alt.send("isready")
        ok, lines = alt.read_until(lambda l: l == "readyok", timeout=120)
        assert ok, f"alt config isready failed: {lines[-5:]} stderr={alt.stderr_lines[-5:]}"

        alt.send("position startpos")
        alt.send("go movetime 250")
        ok, move, lines = alt.wait_bestmove(timeout=30)
        assert ok and any("engine=lc0" in l and "primary=lc0" in l for l in lines), f"config primary=lc0 failed: {lines[-5:]}"
        assert_legal_move(move)

        # Swap back to alt stockfish path via UCI option without rebuild.
        alt.send("setoption name PrimaryEngine value stockfish")
        alt.send("isready")
        ok, _ = alt.read_until(lambda l: l == "readyok", timeout=30)
        assert ok
        alt.send("position startpos")
        alt.send("go depth 6")
        ok, move2, lines2 = alt.wait_bestmove(timeout=30)
        assert ok and any("engine=stockfish" in l for l in lines2), f"alt stockfish path search failed: {lines2[-5:]}"
        assert_legal_move(move2)
        print(f"  config swap ok: lc0 move={move}, alt-sf move={move2}")
    finally:
        alt.close()
        tmp_cfg.unlink(missing_ok=True)
        SF_ALT.unlink(missing_ok=True)


def test_7_cutechess_match() -> None:
    pgn = HOME / "bench" / "results" / "m1_cutechess.pgn"
    pgn.unlink(missing_ok=True)
    cmd = [
        str(CUTECHESS),
        "-engine", f"cmd={EXE}", f"dir={EXE.parent}", "name=Maxxen1.0.0",
        "-engine", f"cmd={SF_EXE}", f"dir={SF_EXE.parent}", "name=Stockfish19",
        "option.Threads=2", "option.Hash=128",
        "-each", "proto=uci", "tc=2+0.02",
        "-games", "2", "-repeat",
        "-openings", f"file={BOOK_DEV}", "format=epd", "order=sequential",
        "-pgnout", str(pgn),
    ]
    t0 = time.time()
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    out = (r.stdout or "") + "\n" + (r.stderr or "")
    if r.returncode != 0 or "Could not initialize" in out or "Finished match" not in out:
        print(out[-2000:])
        raise AssertionError(f"CuteChess match failed rc={r.returncode}")
    assert pgn.is_file(), "CuteChess PGN not written"
    pgn_text = pgn.read_text(encoding="utf-8", errors="replace")
    games = pgn_text.count("[Event ")
    assert games == 2, f"expected 2 games, got {games}"
    results = re.findall(r'\[Result "([^"]+)"\]', pgn_text)
    assert all(rr in ("1-0", "0-1", "1/2-1/2") for rr in results) and len(results) == 2, f"bad results {results}"
    print(f"  CuteChess 2-game match ok in {time.time()-t0:.1f}s results={results}")


def main() -> int:
    if not EXE.is_file():
        print(f"ERROR: missing {EXE}")
        return 1
    eng = EngineProc()
    try:
        print("[1/7] handshake + options")
        test_1_handshake(eng)
        print("[2/7] stockfish search")
        test_2_stockfish_search(eng)
        print("[3/7] stop during infinite search")
        test_3_stop_infinite(eng)
        print("[4/7] PrimaryEngine swap via UCI option")
        test_4_primary_swap(eng)
        print("[5/7] crash recovery (kill stockfish mid-search)")
        test_5_crash_recovery(eng)
    finally:
        eng.close()
        if eng.stderr_lines:
            print("  --- maxxen stderr (last 10) ---")
            for l in eng.stderr_lines[-10:]:
                print("   ", l)

    print("[6/7] config-driven engine swap without rebuild")
    test_6_config_engine_swap()
    print("[7/7] CuteChess 2-game match vs Stockfish 19")
    test_7_cutechess_match()

    print("\nVERDICT: PASS")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except AssertionError as e:
        print(f"\nVERDICT: FAIL -- {e}")
        raise SystemExit(1)
