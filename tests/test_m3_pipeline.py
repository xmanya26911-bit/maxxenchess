#!/usr/bin/env python3
"""M3 acceptance tests: position generation -> SF19+Syzygy oracle labeling -> schema -> H: staging."""
from __future__ import annotations

import gzip
import json
import subprocess
import sys
import time
from pathlib import Path

HOME = Path(r"D:\MAXXENCHESS")
SCRIPTS = HOME / "scripts"
STAGE = HOME / "stage"
PY = sys.executable
LAKE_SYNC = SCRIPTS / "lake_sync.py"


def run_cmd(cmd, timeout=300):
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=str(HOME))
    if r.returncode != 0:
        print("STDOUT:", r.stdout[-2000:])
        print("STDERR:", r.stderr[-2000:])
        raise AssertionError(f"command failed rc={r.returncode}: {' '.join(cmd)}")
    return r


def test_1_positions() -> tuple[Path, dict]:
    out = STAGE / "positions" / "m3_test_positions.jsonl"
    out.unlink(missing_ok=True)
    t0 = time.time()
    r = run_cmd([
        PY, str(SCRIPTS / "collect_positions.py"),
        "--games", "8", "--endgame-seeds", "6", "--positions-target", "70",
        "--nodes", "250", "--max-plies", "45", "--record-every", "2",
        "--seed", "123", "--run-id", "m3test", "--out", str(out),
    ], timeout=240)
    lines = out.read_text(encoding="utf-8").splitlines()
    records = [json.loads(l) for l in lines if l.strip()]
    assert len(records) >= 25, f"too few positions generated: {len(records)}"
    phases = {}
    for rec in records:
        assert rec["schema_version"] == 1
        assert rec["position_id"] and rec["game_id"] and rec["opening_family"]
        assert rec["phase"] in ("opening", "middlegame", "endgame", "tactical")
        assert rec["fen"]
        phases[rec["phase"]] = phases.get(rec["phase"], 0) + 1
    assert phases.get("endgame", 0) >= 4, f"expected endgame seeds in positions: {phases}"
    assert phases.get("opening", 0) >= 1, f"expected opening positions: {phases}"
    print(f"  positions generated={len(records)} phases={phases} elapsed={time.time()-t0:.1f}s")
    return out, {"count": len(records), "phases": phases}


def test_2_oracle_label(positions_path: Path) -> tuple[Path, int, dict]:
    out = STAGE / "labeled" / "m3_test_oracle.jsonl.gz"
    out.unlink(missing_ok=True)
    t0 = time.time()
    r = run_cmd([
        PY, str(SCRIPTS / "oracle_label.py"),
        "--positions", str(positions_path), "--out", str(out),
        "--workers", "3", "--max-positions", "24",
        "--sf-depth", "10", "--probe-depth", "8",
        "--multipv", "5", "--max-candidates", "4",
        "--syzygy-dir", str(HOME / "bench" / "syzygy"),
    ], timeout=360)
    # Last JSON object in stdout is summary
    summary = json.loads(r.stdout[r.stdout.find("{"):])
    assert summary["labeled"] >= 18, f"too few labeled: {summary}"
    assert summary["errors"] == 0, f"oracle labeling errors: {summary}"
    assert out.is_file() and out.stat().st_size > 0

    # Schema validator
    rv = run_cmd([PY, str(SCRIPTS / "validate_oracle_record.py"), str(out)], timeout=60)
    assert "VERDICT: PASS" in rv.stdout, rv.stdout

    with gzip.open(out, "rt", encoding="utf-8") as gz:
        records = [json.loads(l) for l in gz if l.strip()]
    assert len(records) == summary["labeled"]
    fam_split = {}
    syz_candidates = 0
    for rec in records:
        fam = rec["opening_family"]
        if fam in fam_split:
            assert fam_split[fam] == rec["split"], f"split leak for family {fam}"
        else:
            fam_split[fam] = rec["split"]
        assert rec["split"] in ("train", "val", "test")
        cands = rec["candidates"]
        assert len(cands) >= 1
        assert rec["oracle_best_move"] == cands[0]["move_uci"]
        best_exp = max(c["oracle_expected"] for c in cands)
        assert abs(cands[0]["oracle_expected"] - best_exp) < 1e-9
        for c in cands:
            if c.get("syzygy_wdl") is not None:
                syz_candidates += 1
    assert syz_candidates >= 1, "expected at least one Syzygy-labeled candidate from endgame seeds"
    print(f"  oracle labeled={len(records)} syzygy_candidates={syz_candidates} splits={summary['splits']} elapsed={time.time()-t0:.1f}s")
    return out, len(records), summary


def test_3_syzygy_manifest() -> None:
    mpath = HOME / "bench" / "syzygy" / "syzygy_345_manifest.json"
    assert mpath.is_file(), f"missing Syzygy manifest: {mpath}"
    m = json.loads(mpath.read_text(encoding="utf-8"))
    assert m["file_count"] == 290, f"expected 290 Syzygy files, got {m['file_count']}"
    assert m["total_bytes"] == 983957920, f"unexpected total bytes {m['total_bytes']}"
    print(f"  syzygy manifest ok files={m['file_count']} bytes={m['total_bytes']}")


def stage_and_verify(src: Path, rel_dst: str, dataset_id: str, tier: str, record_count: int) -> None:
    r = run_cmd([
        PY, str(LAKE_SYNC), "--src", str(src), "--relative-dst", rel_dst,
        "--dataset-id", dataset_id, "--tier", tier, "--schema-version", "1",
        "--record-count", str(record_count),
    ], timeout=120)
    assert "OK   manifest=" in r.stdout, r.stdout
    manifest = Path(r"H:\MAXXENCHESS\manifests") / f"{dataset_id}.json"
    r2 = run_cmd([PY, str(LAKE_SYNC), "--verify-manifest", str(manifest)], timeout=120)
    assert "OK  " in r2.stdout, r2.stdout
    print(f"  staged+verified {rel_dst} manifest={manifest.name}")


def main() -> int:
    print("[1/4] position generator")
    pos_path, _ = test_1_positions()

    print("[2/4] oracle-Q labeling (SF19 deep + 5-piece Syzygy)")
    oracle_path, n_labeled, _ = test_2_oracle_label(pos_path)

    print("[3/4] Syzygy 5-piece manifest check")
    test_3_syzygy_manifest()

    print("[4/4] stage oracle shard to H:\\MAXXENCHESS\\labeled\\oracle_q")
    stage_and_verify(oracle_path, "labeled/oracle_q/m3_test_oracle_seed.jsonl.gz", "m3-oracle-seed-test", "labeled", n_labeled)

    print("\nVERDICT: PASS")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except AssertionError as e:
        print(f"\nVERDICT: FAIL -- {e}")
        raise SystemExit(1)
