#!/usr/bin/env python3
"""End-to-end live hybrid Syzygy 5-piece routing check for M4."""
from __future__ import annotations

import json
import queue
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

HOME = Path(r"D:\MAXXENCHESS")
sys.path.insert(0, str(HOME / "tools" / "pylibs"))
import chess  # noqa: E402
import chess.syzygy  # noqa: E402

EXE = HOME / "build" / "maxxen-1.0.0.exe"
CONFIG = HOME / "config" / "maxxen.toml"


def main() -> int:
    fen = "8/8/8/8/4k3/8/8/3QK3 w - - 0 1"
    stage_rel = "stage/m4_test_syzygy"
    stage_dir = HOME / stage_rel
    if stage_dir.exists():
        shutil.rmtree(stage_dir)
    cfg = HOME / "config" / "_test_m4_syzygy.toml"
    txt = CONFIG.read_text(encoding="utf-8")
    txt = txt.replace('stage_dir = "stage"', f'stage_dir = "{stage_rel}"')
    txt = txt.replace("log_all = false", "log_all = true")
    cfg.write_text(txt, encoding="utf-8")

    p = subprocess.Popen(
        [str(EXE), "--config", str(cfg)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", errors="replace", bufsize=1, cwd=str(HOME),
    )
    q: queue.Queue[str] = queue.Queue()
    stderr_lines: list[str] = []
    threading.Thread(target=lambda: [q.put(l.rstrip("\r\n")) for l in p.stdout] or q.put("__EOF__"), daemon=True).start()
    threading.Thread(target=lambda: [stderr_lines.append(l.rstrip()) for l in p.stderr], daemon=True).start()

    def send(line: str):
        assert p.stdin is not None
        p.stdin.write(line + "\n")
        p.stdin.flush()

    def wait_until(pred, timeout=60.0):
        lines = []
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                l = q.get(timeout=min(0.2, max(0.01, deadline - time.time())))
            except queue.Empty:
                if p.poll() is not None:
                    break
                continue
            if l == "__EOF__":
                break
            lines.append(l)
            if pred(l):
                return True, lines
        return False, lines

    move = ""
    telemetry = ""
    try:
        send("uci")
        assert wait_until(lambda l: l == "uciok", 10)[0]
        send("isready")
        ok, lines = wait_until(lambda l: l == "readyok", 120)
        assert ok, f"isready failed: {lines[-5:]} stderr={stderr_lines[-5:]}"
        send("ucinewgame")
        send(f"position fen {fen}")
        send("go movetime 300")
        ok, lines = wait_until(lambda l: l.startswith("bestmove "), 45)
        assert ok, f"no bestmove: {lines[-5:]} stderr={stderr_lines[-5:]}"
        parts = lines[-1].split()
        move = parts[1] if len(parts) > 1 else ""
        infos = [l for l in lines if "info string maxxen" in l]
        assert infos, f"missing telemetry: {lines[-5:]}"
        telemetry = infos[-1]
        assert "syz=1" in telemetry, f"expected syz=1 in telemetry: {telemetry}"
    finally:
        try:
            send("quit")
        except Exception:
            pass
        try:
            p.wait(timeout=5)
        except Exception:
            p.kill()

    board = chess.Board(fen)
    mv = chess.Move.from_uci(move)
    assert mv in board.legal_moves, f"illegal chosen move {move}"
    board.push(mv)
    tb = chess.syzygy.open_tablebase(str(HOME / "bench" / "syzygy"))
    try:
        if board.is_checkmate():
            wdl_mover = 2
        else:
            wdl_mover = -int(tb.probe_wdl(board))
    finally:
        tb.close()
    assert wdl_mover == 2, f"chosen move {move} not winning: wdl_mover={wdl_mover}"

    logs = sorted((stage_dir / "disagreements").glob("hybrid_*.jsonl"))
    assert logs, "no log file"
    rec = json.loads(logs[-1].read_text(encoding="utf-8").splitlines()[0])
    assert rec["fusion"]["syzygy_used"] is True, f"syzygy_used false: {rec['fusion']}"
    assert any(c.get("syzygy_wdl") is not None for c in rec["candidates"]), "no candidate syzygy_wdl logged"
    r = subprocess.run([sys.executable, str(HOME / "scripts" / "validate_candidate_record.py"), str(logs[-1])],
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 0 and "VERDICT: PASS" in r.stdout, f"schema fail: {r.stdout}"
    cfg.unlink(missing_ok=True)
    print(f"  live syzygy move={move} wdl_mover=+2 telemetry={telemetry}")
    print("  syzygy log schema PASS (syzygy_used=True)")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except AssertionError as e:
        print(f"VERDICT: FAIL -- {e}")
        raise SystemExit(1)
