#!/usr/bin/env python3
"""M4 end-to-end acceptance: ranker tests, parity, held-out evaluation, hybrid UCI match."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

HOME = Path(r"D:\MAXXENCHESS")
MODEL = HOME / "models" / "maxxen1.0.0.ranker"
DEFAULT_DATA = HOME / "stage" / "labeled" / "oracle_q_seed1000_v2.jsonl.gz"
SCHEMA_VALIDATOR = HOME / "scripts" / "validate_candidate_record.py"


def run_step(name: str, cmd: list[str], timeout: float = 900) -> subprocess.CompletedProcess:
    print(f"[{name}] {' '.join(cmd)}", flush=True)
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    out = (r.stdout or "").strip()
    if out:
        tail = "\n".join(out.splitlines()[-12:])
        print(tail, flush=True)
    if r.returncode != 0:
        print("STDERR:", (r.stderr or "")[-2000:], flush=True)
        raise AssertionError(f"{name} failed rc={r.returncode}")
    return r


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(DEFAULT_DATA))
    ap.add_argument("--model", default=str(MODEL))
    ap.add_argument("--skip-match", action="store_true")
    args = ap.parse_args()

    data = Path(args.data)
    assert data.is_file(), f"missing labeled dataset: {data}"
    assert Path(args.model).is_file(), f"missing model: {args.model}"

    print("[1/5] M4 ranker unit + live hybrid + fallback + live Syzygy tests")
    r1 = run_step("m4_ranker", [sys.executable, str(HOME / "tests" / "test_m4_ranker.py")], timeout=300)
    assert "VERDICT: PASS" in r1.stdout

    print("[2/5] Python<->C++ ranker feature parity")
    r2 = run_step(
        "parity",
        [sys.executable, str(HOME / "tests" / "test_ranker_parity.py"),
         "--model", args.model, "--data", str(data), "--limit", "80"],
        timeout=180,
    )
    assert "VERDICT: PASS" in r2.stdout

    print("[3/5] Held-out test evaluation vs SF top-1 and Level-2 arbiters")
    eval_json = HOME / "models" / "maxxen1.0.0.eval.json"
    r3 = run_step(
        "eval",
        [sys.executable, str(HOME / "scripts" / "eval_ranker.py"),
         "--model", args.model, "--data", str(data), "--split", "test",
         "--out-json", str(eval_json)],
        timeout=180,
    )
    assert "VERDICT: PASS" in r3.stdout, f"ranker did not beat Level-2 baseline:\n{r3.stdout}"

    print("[4/5] Hybrid UCI match in CuteChess with ranker active")
    if args.skip_match:
        print("  skipped by --skip-match")
    else:
        r4 = run_step(
            "hybrid_match",
            [sys.executable, str(HOME / "scripts" / "run_sprt.py"),
             "--name", "m4_hybrid_match", "--matchup", "maxxen_vs_sf",
             "--games", "2", "--concurrency", "1", "--st", "1",
             "--book", str(HOME / "bench" / "books" / "dev_16.epd"),
             "--ranker-enabled", "--ranker-weight", "0.25", "--ranker-threshold", "0.25",
             "--sf-threads", "2", "--sf-hash", "128", "--log-all"],
            timeout=900,
        )
        assert "VERDICT: PASS" in r4.stdout
        report = json.loads((HOME / "bench" / "results" / "m4_hybrid_match" / "report.json").read_text(encoding="utf-8"))
        assert report["pgn_games"] == 2, f"expected 2 games: {report['pgn_games']}"
        assert report["engine_a_raw_scores"]["incomplete"] == 0, f"incomplete games: {report['engine_a_raw_scores']}"
        log_txt = (HOME / "bench" / "results" / "m4_hybrid_match" / "cutechess.log").read_text(encoding="utf-8", errors="replace")
        assert "Could not initialize" not in log_txt, "engine init failure in CuteChess log"
        stage_dir = HOME / "bench" / "results" / "m4_hybrid_match" / "stage_a" / "disagreements"
        logs = sorted(stage_dir.glob("hybrid_*.jsonl"))
        assert logs, f"no hybrid match logs at {stage_dir}"
        rv = run_step(
            "match_log_schema",
            [sys.executable, str(SCHEMA_VALIDATOR), str(logs[-1])],
            timeout=60,
        )
        assert "VERDICT: PASS" in rv.stdout
        recs = [json.loads(l) for l in logs[-1].read_text(encoding="utf-8").splitlines() if l.strip()]
        ranker_records = sum(1 for x in recs if x.get("fusion", {}).get("ranker_used"))
        print(f"  hybrid match complete: logs={len(recs)} ranker_used_records={ranker_records}")

    print("[5/5] Summary")
    print(f"  model={args.model} data={data}")
    print("\nVERDICT: PASS")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except AssertionError as e:
        print(f"\nVERDICT: FAIL -- {e}")
        raise SystemExit(1)
