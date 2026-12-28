#!/usr/bin/env python3
"""M4 acceptance tests: MaxxenRanker C++ inference, blending, confidence fallback, logging."""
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
FUSION_TEST_EXE = HOME / "build" / "maxxen_fusion_tests.exe"
CONFIG = HOME / "config" / "maxxen.toml"
MODEL = HOME / "models" / "maxxen1.0.0.ranker"
SCHEMA_VALIDATOR = HOME / "scripts" / "validate_candidate_record.py"

sys.path.insert(0, str(HOME / "scripts"))
import validate_candidate_record as vcr  # noqa: E402

MOVE_RE = re.compile(r"^[a-h][1-8][a-h][1-8][qrbn]?$")


class EngineProc:
    def __init__(self, args: list[str] | None = None):
        cmd = [str(EXE)] + (args or [])
        self.proc = subprocess.Popen(
            cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace", bufsize=1, cwd=str(HOME),
        )
        self.q: queue.Queue[str] = queue.Queue()
        self.stderr_lines: list[str] = []
        threading.Thread(target=self._read_stdout, daemon=True).start()
        threading.Thread(target=self._read_stderr, daemon=True).start()

    def _read_stdout(self):
        for line in self.proc.stdout:
            self.q.put(line.rstrip("\r\n"))
        self.q.put("__EOF__")

    def _read_stderr(self):
        for line in self.proc.stderr:
            self.stderr_lines.append(line.rstrip("\r\n"))

    def send(self, line: str):
        self.proc.stdin.write(line + "\n")
        self.proc.stdin.flush()

    def read_until(self, pred, timeout=30.0):
        lines = []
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
            if pred(line):
                return True, lines
        return False, lines

    def wait_bestmove(self, timeout=40.0):
        ok, lines = self.read_until(lambda l: l.startswith("bestmove "), timeout=timeout)
        if not ok:
            return False, "", lines
        parts = lines[-1].split()
        return True, (parts[1] if len(parts) > 1 else ""), lines

    def close(self):
        try:
            self.send("quit")
        except Exception:
            pass
        try:
            self.proc.wait(timeout=5)
        except Exception:
            self.proc.kill()
            self.proc.wait(timeout=5)


def run_with_config(tmp_cfg: Path, expect_ranker: bool, weight: str, stage_sub: str):
    stage_dir = HOME / "stage" / stage_sub
    if stage_dir.exists():
        shutil.rmtree(stage_dir)
    txt = CONFIG.read_text(encoding="utf-8")
    txt = txt.replace('stage_dir = "stage"', f'stage_dir = "stage/{stage_sub}"')
    txt = txt.replace("log_all = false", "log_all = true")
    txt = txt.replace("weight_ranker = 0.25", f"weight_ranker = {weight}")
    txt = txt.replace("confidence_fallback_threshold = 0.25",
                      "confidence_fallback_threshold = 0.0" if expect_ranker else "confidence_fallback_threshold = 0.99")
    tmp_cfg.write_text(txt, encoding="utf-8")

    eng = EngineProc(["--config", str(tmp_cfg)])
    try:
        eng.send("uci")
        ok, _ = eng.read_until(lambda l: l == "uciok", timeout=10)
        assert ok
        eng.send("isready")
        ok, lines = eng.read_until(lambda l: l == "readyok", timeout=120)
        assert ok, f"isready failed: {lines[-5:]} stderr={eng.stderr_lines[-5:]}"
        eng.send("ucinewgame")
        eng.send("position startpos")
        eng.send("go movetime 500")
        ok, move, lines = eng.wait_bestmove(timeout=40)
        assert ok, f"hybrid search failed: {lines[-10:]} stderr={eng.stderr_lines[-10:]}"
        assert move and move != "0000" and MOVE_RE.match(move), f"invalid move {move!r}"
        infos = [l for l in lines if "info string maxxen" in l]
        assert infos, f"missing telemetry: {lines[-5:]}"
        telemetry = infos[-1]
        if expect_ranker:
            assert "mode=hybrid" in telemetry and "ranker=1" in telemetry and f"w_rank={weight}" in telemetry, f"expected ranker active: {telemetry}"
        else:
            assert "mode=hybrid" in telemetry and "ranker=0" in telemetry and "w_rank=0.00" in telemetry, f"expected ranker fallback: {telemetry}"
        stderr_text = "\n".join(eng.stderr_lines)
        if expect_ranker:
            assert "ranker loaded:" in stderr_text, f"expected ranker load log, stderr={stderr_text[-500:]}"
        return move, telemetry, stage_dir, stderr_text
    finally:
        eng.close()


def main() -> int:
    assert MODEL.is_file(), f"missing ranker model: {MODEL}"

    print("[1/4] C++ fusion + ranker unit tests")
    r = subprocess.run([str(FUSION_TEST_EXE)], capture_output=True, text=True, timeout=30)
    out = (r.stdout or "") + (r.stderr or "")
    assert r.returncode == 0 and "FUSION_UNIT_TESTS_PASS" in out and "RANKER_UNIT_TESTS_PASS" in out, f"unit tests failed: {out}"
    print("  unit tests: FUSION_UNIT_TESTS_PASS + RANKER_UNIT_TESTS_PASS")

    print("[2/4] live hybrid with ranker active (weight=0.35, threshold=0.0)")
    cfg1 = HOME / "config" / "_test_m4_ranker.toml"
    mv1, tel1, stage1, _ = run_with_config(cfg1, expect_ranker=True, weight="0.35", stage_sub="m4_test_active")
    print(f"  ranker active move={mv1}: {tel1}")

    logs1 = sorted((stage1 / "disagreements").glob("hybrid_*.jsonl"))
    assert logs1, "no log file from ranker-active run"
    rv = subprocess.run([sys.executable, str(SCHEMA_VALIDATOR), str(logs1[-1])], capture_output=True, text=True, timeout=30)
    assert rv.returncode == 0 and "VERDICT: PASS" in rv.stdout, f"schema validator failed: {rv.stdout}\n{rv.stderr}"
    recs = [json.loads(l) for l in logs1[-1].read_text(encoding="utf-8").splitlines() if l.strip()]
    assert recs and recs[0]["fusion"]["ranker_used"] is True and abs(recs[0]["fusion"]["ranker_weight"] - 0.35) < 1e-9
    assert all("ranker_logit" in c and "ranker_prob" in c and c.get("ranker_used") is True for c in recs[0]["candidates"])
    print(f"  log record schema PASS: ranker_used=True weight=0.35 candidates={len(recs[0]['candidates'])}")

    print("[3/5] confidence fallback (threshold=0.99 disables ranker)")
    cfg2 = HOME / "config" / "_test_m4_ranker_fallback.toml"
    mv2, tel2, stage2, _ = run_with_config(cfg2, expect_ranker=False, weight="0.35", stage_sub="m4_test_fallback")
    print(f"  fallback move={mv2}: {tel2}")

    print("[4/5] cleanup temp configs")
    cfg1.unlink(missing_ok=True)
    cfg2.unlink(missing_ok=True)

    print("[5/5] live hybrid Syzygy 5-piece routing")
    sfy = subprocess.run(
        [sys.executable, str(HOME / "tests" / "_m4_live_syzygy.py")],
        capture_output=True, text=True, timeout=120,
    )
    print((sfy.stdout or "").strip())
    if sfy.returncode != 0:
        raise AssertionError(f"live syzygy routing failed: {sfy.stdout}\n{sfy.stderr}")
    print("\nVERDICT: PASS")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except AssertionError as e:
        print(f"\nVERDICT: FAIL -- {e}")
        raise SystemExit(1)
