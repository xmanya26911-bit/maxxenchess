#!/usr/bin/env python3
"""Unit tests for scripts/run_sprt.py CuteChess BayesElo SPRT LLR reproduction."""
from __future__ import annotations

import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import run_sprt as rs  # noqa: E402


def main() -> int:
    # Known CuteChess 1.5.1 -sprt elo0=0 elo1=10 alpha=0.05 beta=0.05 outputs
    # from MAXXEN Wave-1 / M6 GPU SPRT v4 reports (CuteChess prints 3 sig figs).
    cases = [
        # (w, d, l, expected_cutechess_llr)
        (2, 0, 0, 0.0716),
        (0, 1, 1, -0.0578),
        (0, 2, 2, -0.133),
        (1, 3, 0, 0.0818),
        (1, 2, 1, -0.00418),
        (2, 3, 1, 0.0492),
        (1, 5, 2, -0.0795),
        (5, 5, 0, 0.412),
        (1, 4, 5, -0.221),
        (6, 8, 2, 0.226),
    ]
    for w, d, l, expected in cases:
        res = rs.compute_elo_and_llr(w, d, l, 0.0, 10.0, 0.05, 0.05)
        llr = res["llr_bayeselo_sprt"]
        tol = 0.0006  # CuteChess prints 3 significant figures
        assert abs(llr - expected) <= tol, (
            f"LLR mismatch for {w}W/{d}D/{l}L: got {llr:.6f}, expected ~{expected} (tol {tol})"
        )
        assert abs(res["llr_wald_approx"] - round(llr, 4)) < 1e-12
        assert res["llr_method"] == "cutechess_bayeselo_sprt"
        assert abs(res["llr_bounds"][0] - round(math.log(0.05 / 0.95), 3)) < 1e-12
        assert abs(res["llr_bounds"][1] - round(math.log(0.95 / 0.05), 3)) < 1e-12
        # Sign must agree with CuteChess LLR (fixes inverted sign bug)
        assert (llr >= 0) == (expected >= 0), f"sign mismatch for {w}/{d}/{l}"

    # Zero games returns empty dict.
    assert rs.compute_elo_and_llr(0, 0, 0, 0.0, 10.0, 0.05, 0.05) == {}

    # Exact closed-form regression from CuteChess v1.5.1 sprt.cpp for 1W/5D/2L.
    exact = rs.compute_elo_and_llr(1, 5, 2, 0.0, 10.0, 0.05, 0.05)
    assert abs(exact["llr_bayeselo_sprt"] - (-0.07950419)) < 1e-6, exact["llr_bayeselo_sprt"]

    print("RUN_SPRT_LLR_UNIT_TESTS_PASS")
    print("VERDICT: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
