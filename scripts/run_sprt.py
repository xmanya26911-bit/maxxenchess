#!/usr/bin/env python3
"""Run CuteChess CLI SPRT matches for MAXXEN 1.0.0 and archive PGN/report to H:."""
from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import sys
import time
from pathlib import Path

HOME = Path(r"D:\MAXXENCHESS")
CUTECHESS = HOME / "bench" / "cutechess" / "cutechess-1.5.1-win64" / "cutechess-cli.exe"
MAXXEN_EXE = HOME / "build" / "maxxen-1.0.0.exe"
SF_EXE = HOME / "engines" / "stockfish-19" / "stockfish.exe"
LC0_EXE = HOME / "engines" / "lc0" / "onnx-dml" / "lc0.exe"
BASE_CONFIG = HOME / "config" / "maxxen.toml"
DEFAULT_BOOK = HOME / "bench" / "books" / "UHO_Lichess_4852_v1.epd"
DEV_BOOK = HOME / "bench" / "books" / "dev_16.epd"
LAKE_SYNC = HOME / "scripts" / "lake_sync.py"


def make_config(tmp_cfg: Path, stage_rel: str, fusion_mode: str | None = None,
                ranker_enabled: bool | None = None, ranker_weight: float | None = None,
                ranker_threshold: float | None = None, sf_threads: int | None = None,
                sf_hash: int | None = None, log_all: bool = False) -> None:
    txt = BASE_CONFIG.read_text(encoding="utf-8")
    txt = txt.replace('stage_dir = "stage"', f'stage_dir = "{stage_rel}"')
    if log_all:
        txt = txt.replace("log_all = false", "log_all = true")
    if fusion_mode is not None:
        txt = re.sub(r"(?m)^mode = .*$", f'mode = "{fusion_mode}"', txt, count=1)
    if ranker_enabled is not None:
        txt = re.sub(r"(?m)^enabled = true$", "enabled = true", txt, count=1)
        # Only replace enabled inside [ranker] section.
        lines = txt.splitlines()
        sec = ""
        for i, line in enumerate(lines):
            if line.strip().startswith("[") and line.strip().endswith("]"):
                sec = line.strip()[1:-1]
            elif sec == "ranker" and line.strip().startswith("enabled"):
                lines[i] = f"enabled = {'true' if ranker_enabled else 'false'}"
        txt = "\n".join(lines) + "\n"
    if ranker_weight is not None:
        txt = re.sub(r"(?m)^weight_ranker = .*$", f"weight_ranker = {ranker_weight}", txt)
    if ranker_threshold is not None:
        txt = re.sub(
            r"(?m)^confidence_fallback_threshold = .*$",
            f"confidence_fallback_threshold = {ranker_threshold}",
            txt,
        )
    if sf_threads is not None:
        lines = txt.splitlines()
        sec = ""
        for i, line in enumerate(lines):
            if line.strip().startswith("[") and line.strip().endswith("]"):
                sec = line.strip()[1:-1]
            elif sec == "engines.stockfish" and line.strip().startswith("threads"):
                lines[i] = f"threads = {sf_threads}"
        txt = "\n".join(lines) + "\n"
    if sf_hash is not None:
        lines = txt.splitlines()
        sec = ""
        for i, line in enumerate(lines):
            if line.strip().startswith("[") and line.strip().endswith("]"):
                sec = line.strip()[1:-1]
            elif sec == "engines.stockfish" and line.strip().startswith("hash_mb"):
                lines[i] = f"hash_mb = {sf_hash}"
        txt = "\n".join(lines) + "\n"
    tmp_cfg.write_text(txt, encoding="utf-8")


def compute_elo_and_llr(w: int, d: int, l: int, elo0: float, elo1: float, alpha: float, beta: float):
    n = w + d + l
    if n == 0:
        return {}
    score = (w + 0.5 * d) / n
    if 1e-9 < score < 1.0 - 1e-9:
        elo = -400.0 * math.log10(1.0 / score - 1.0)
    else:
        elo = 10000.0 if score >= 1.0 else -10000.0
    # Normal approx 95% CI for Elo (score SE via trinomial approximation).
    var_score = (
        w * (1.0 - score) ** 2 + d * (0.5 - score) ** 2 + l * (0.0 - score) ** 2
    ) / max(1, n - 1) / n
    se_score = math.sqrt(max(var_score, 0.0))
    if 1e-9 < score < 1.0 - 1e-9 and se_score > 0:
        lo = max(1e-9, min(1.0 - 1e-9, score - 1.96 * se_score))
        hi = max(1e-9, min(1.0 - 1e-9, score + 1.96 * se_score))
        elo_lo = -400.0 * math.log10(1.0 / lo - 1.0)
        elo_hi = -400.0 * math.log10(1.0 / hi - 1.0)
    else:
        elo_lo = elo_hi = elo
    # SPRT LLR for logistic model (Elo0 vs Elo1) using draw-compressed effective sample size.
    p0 = 1.0 / (1.0 + 10.0 ** (-elo0 / 400.0))
    p1 = 1.0 / (1.0 + 10.0 ** (-elo1 / 400.0))
    eff_n = max(1.0, n * (1.0 - d / n))
    p_obs = (w + 0.5 * d) / n
    p_obs = max(1e-6, min(1.0 - 1e-6, p_obs))
    llr = eff_n * (
        (p_obs - p1) * math.log(p0 / p1)
        + (1.0 - p_obs) * math.log((1.0 - p0) / (1.0 - p1))
    )
    # Stable label kept for reporting; actual LLR comes from CuteChess SPRT lines.
    elo_center = 0.5 * (elo0 + elo1)
    lower = math.log(beta / (1.0 - alpha))
    upper = math.log((1.0 - beta) / alpha)
    return {
        "games": n,
        "wins": w,
        "draws": d,
        "losses": l,
        "score": round(score, 6),
        "elo_est": round(elo, 2),
        "elo_ci95": [round(elo_lo, 2), round(elo_hi, 2)],
        "llr_wald_approx": round(llr, 3),
        "llr_bounds": [round(lower, 3), round(upper, 3)],
        "llr_center_elo": elo_center,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--matchup", choices=["maxxen_vs_sf", "ablation_ranker", "sf_baseline"], required=True)
    ap.add_argument("--games", type=int, default=20)
    ap.add_argument("--concurrency", type=int, default=1)
    ap.add_argument("--tc", default="10+0.1")
    ap.add_argument("--st", type=float, default=0.0, help="Fixed seconds per move (overrides --tc)")
    ap.add_argument("--book", default=str(DEV_BOOK))
    ap.add_argument("--elo0", type=float, default=0.0)
    ap.add_argument("--elo1", type=float, default=10.0)
    ap.add_argument("--alpha", type=float, default=0.05)
    ap.add_argument("--beta", type=float, default=0.05)
    ap.add_argument("--fusion-mode", default="hybrid")
    ap.add_argument("--ranker-enabled", action="store_true", default=True)
    ap.add_argument("--ranker-weight", type=float, default=0.25)
    ap.add_argument("--ranker-threshold", type=float, default=0.25)
    ap.add_argument("--sf-threads", type=int, default=2)
    ap.add_argument("--sf-hash", type=int, default=128)
    ap.add_argument("--lc0-backend", default="onnx-cpu")
    ap.add_argument("--lc0-weights", default=str(HOME / "engines" / "lc0" / "t1-256x10-distilled-swa-2432500.pb.gz"))
    ap.add_argument("--log-all", action="store_true")
    ap.add_argument("--stage-lake", action="store_true")
    args = ap.parse_args()

    out_dir = HOME / "bench" / "results" / args.name
    out_dir.mkdir(parents=True, exist_ok=True)
    pgn = out_dir / f"{args.name}.pgn"
    pgn.unlink(missing_ok=True)

    cmd = [str(CUTECHESS)]
    tmp_cfgs: list[Path] = []
    if args.matchup == "maxxen_vs_sf":
        cfg_a = out_dir / "maxxen_a.toml"
        make_config(
            cfg_a,
            f"bench/results/{args.name}/stage_a",
            fusion_mode=args.fusion_mode,
            ranker_enabled=args.ranker_enabled,
            ranker_weight=args.ranker_weight,
            ranker_threshold=args.ranker_threshold,
            sf_threads=args.sf_threads,
            sf_hash=args.sf_hash,
            log_all=args.log_all,
        )
        tmp_cfgs.append(cfg_a)
        cmd += [
            "-engine", f"cmd={MAXXEN_EXE}", f"dir={MAXXEN_EXE.parent}", "name=Maxxen",
            f"arg=--config", f"arg={cfg_a}",
            "-engine", f"cmd={SF_EXE}", f"dir={SF_EXE.parent}", "name=Stockfish19",
            f"option.Threads={args.sf_threads}", f"option.Hash={args.sf_hash}",
        ]
    elif args.matchup == "ablation_ranker":
        cfg_a = out_dir / "maxxen_ranker.toml"
        cfg_b = out_dir / "maxxen_noranker.toml"
        make_config(
            cfg_a, f"bench/results/{args.name}/stage_a",
            fusion_mode=args.fusion_mode, ranker_enabled=True,
            ranker_weight=args.ranker_weight, ranker_threshold=args.ranker_threshold,
            sf_threads=args.sf_threads, sf_hash=args.sf_hash, log_all=args.log_all,
        )
        make_config(
            cfg_b, f"bench/results/{args.name}/stage_b",
            fusion_mode=args.fusion_mode, ranker_enabled=False,
            ranker_weight=args.ranker_weight, ranker_threshold=args.ranker_threshold,
            sf_threads=args.sf_threads, sf_hash=args.sf_hash, log_all=args.log_all,
        )
        tmp_cfgs += [cfg_a, cfg_b]
        cmd += [
            "-engine", f"cmd={MAXXEN_EXE}", f"dir={MAXXEN_EXE.parent}", "name=MaxxenRanker",
            f"arg=--config", f"arg={cfg_a}",
            "-engine", f"cmd={MAXXEN_EXE}", f"dir={MAXXEN_EXE.parent}", "name=MaxxenNoRanker",
            f"arg=--config", f"arg={cfg_b}",
        ]
    else:
        cmd += [
            "-engine", f"cmd={MAXXEN_EXE}", f"dir={MAXXEN_EXE.parent}", "name=MaxxenSF",
            f"option.FusionMode=stockfish_only",
            "-engine", f"cmd={SF_EXE}", f"dir={SF_EXE.parent}", "name=Stockfish19",
            f"option.Threads={args.sf_threads}", f"option.Hash={args.sf_hash}",
        ]

    if args.st > 0:
        each_time = ["-each", "proto=uci", f"st={args.st}", "timemargin=5000"]
        tc_label = f"st={args.st}"
    else:
        each_time = ["-each", "proto=uci", f"tc={args.tc}"]
        tc_label = args.tc
    cmd += [
        *each_time,
        "-games", str(args.games), "-repeat",
        "-concurrency", str(args.concurrency),
        "-openings", f"file={args.book}", "format=epd", "order=sequential",
        "-sprt", f"elo0={args.elo0}", f"elo1={args.elo1}", f"alpha={args.alpha}", f"beta={args.beta}",
        "-pgnout", str(pgn),
    ]

    t0 = time.time()
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=7200)
    elapsed = round(time.time() - t0, 2)
    out = (proc.stdout or "") + "\n" + (proc.stderr or "")
    (out_dir / "cutechess.log").write_text(out, encoding="utf-8")

    pgn_text = pgn.read_text(encoding="utf-8", errors="replace") if pgn.is_file() else ""
    results = re.findall(r'\[Result "([^"]+)"\]', pgn_text)
    w = results.count("1-0")
    l = results.count("0-1")
    d = results.count("1/2-1/2")
    # Map 1-0/0-1 to engine A (first engine) wins/losses depending on white assignment?
    # CuteChess alternates colors with -repeat; PGN Result is white/black perspective.
    # For per-engine W/D/L, parse White/Black tags; here report raw white/black and total decisive/draw.
    # Better: parse each game block for White/Black names and Result.
    eng_a_w = eng_b_w = draws = incomplete = 0

    def is_engine_a(name: str) -> bool:
        if args.matchup == "ablation_ranker":
            return name.startswith("MaxxenRanker")
        if args.matchup == "sf_baseline":
            return name.startswith("MaxxenSF")
        return name.startswith("Maxxen")

    for m in re.finditer(r'\[White "([^"]+)"\][\s\S]*?\[Black "([^"]+)"\][\s\S]*?\[Result "([^"]+)"\]', pgn_text):
        white, black, res = m.group(1), m.group(2), m.group(3)
        if res == "1/2-1/2":
            draws += 1
        elif res == "1-0":
            if is_engine_a(white):
                eng_a_w += 1
            else:
                eng_b_w += 1
        elif res == "0-1":
            if is_engine_a(black):
                eng_a_w += 1
            else:
                eng_b_w += 1
        else:
            incomplete += 1
    stats = compute_elo_and_llr(eng_a_w, draws, eng_b_w, args.elo0, args.elo1, args.alpha, args.beta)
    sprt_lines = [l for l in out.splitlines() if "SPRT" in l or "LLR" in l or "Finished match" in l]
    report = {
        "name": args.name,
        "matchup": args.matchup,
        "elapsed_sec": elapsed,
        "returncode": proc.returncode,
        "tc": tc_label,
        "games_requested": args.games,
        "pgn_games": len(results),
        "engine_a": "Maxxen" if args.matchup != "sf_baseline" else "MaxxenSF",
        "engine_a_raw_scores": {"wins": eng_a_w, "draws": draws, "losses": eng_b_w, "incomplete": incomplete},
        "white_perspective": {"1-0": w, "draws": d, "0-1": l},
        "sprt_stats": stats,
        "cutechess_sprt_lines": sprt_lines[-8:],
        "cmd": cmd,
        "pgn": str(pgn),
        "configs": [str(c) for c in tmp_cfgs],
    }
    (out_dir / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2), flush=True)

    if args.stage_lake and pgn.is_file():
        manifest_id = f"sprt-{args.name}"
        r1 = subprocess.run(
            [sys.executable, str(LAKE_SYNC), "--src", str(pgn),
             "--relative-dst", f"sprt/{args.name}/{pgn.name}",
             "--dataset-id", manifest_id, "--tier", "sprt", "--schema-version", "1"],
            capture_output=True, text=True, timeout=300,
        )
        print(r1.stdout.strip(), flush=True)
        if r1.returncode != 0:
            print(r1.stderr, flush=True)
    print("VERDICT: PASS" if proc.returncode == 0 and len(results) == args.games else "VERDICT: FAIL -- match did not complete")
    return 0 if proc.returncode == 0 and len(results) == args.games else 1


if __name__ == "__main__":
    raise SystemExit(main())
