#!/usr/bin/env python3
"""Run CuteChess CLI SPRT matches for MAXXEN 1.0.0 and archive PGN/report to H:."""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HOME = Path(os.environ.get("MAXXEN_HOME", r"D:\MAXXENCHESS" if os.name == "nt" else "/tmp/maxxen_home"))
CUTECHESS = HOME / "bench" / "cutechess" / "cutechess-1.5.1-win64" / "cutechess-cli.exe"
MAXXEN_EXE = HOME / "build" / "maxxen-1.0.0.exe"
SF_EXE = HOME / "engines" / "stockfish-19" / "stockfish.exe"
LC0_EXE = HOME / "engines" / "lc0" / "onnx-dml" / "lc0.exe"
BASE_CONFIG = HOME / "config" / "maxxen.toml"
DEFAULT_BOOK = HOME / "bench" / "books" / "UHO_Lichess_4852_v1.epd"
DEV_BOOK = HOME / "bench" / "books" / "dev_16.epd"
UHO200_BOOK = HOME / "bench" / "books" / "uho_200.epd"
LAKE_SYNC = HOME / "scripts" / "lake_sync.py"


def toml_array(items: list[str]) -> str:
    return "[" + ", ".join(json.dumps(x) for x in items) + "]"


def set_section_key(txt: str, section: str, key: str, literal: str) -> str:
    """Set key = literal inside [section], appending the key if missing."""
    lines = txt.splitlines()
    sec = ""
    sec_start = -1
    sec_end = len(lines)
    for i, line in enumerate(lines):
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            if sec == section and sec_start >= 0:
                sec_end = i
                break
            sec = s[1:-1]
            if sec == section:
                sec_start = i
        elif sec == section and re.match(rf"^\s*{re.escape(key)}\s*=", line):
            lines[i] = f"{key} = {literal}"
            return "\n".join(lines) + "\n"
    if sec == section:
        sec_end = len(lines)
    if sec_start >= 0:
        lines.insert(sec_end, f"{key} = {literal}")
    else:
        if lines and lines[-1].strip():
            lines.append("")
        lines.append(f"[{section}]")
        lines.append(f"{key} = {literal}")
    return "\n".join(lines) + "\n"


def make_config(
    tmp_cfg: Path,
    stage_rel: str,
    base_config: Path = BASE_CONFIG,
    fusion_mode: str | None = None,
    lc0_enabled: bool | None = None,
    ranker_enabled: bool | None = None,
    ranker_weight: float | None = None,
    ranker_threshold: float | None = None,
    ranker_model: str | None = None,
    sf_threads: int | None = None,
    sf_hash: int | None = None,
    sf_path: str | None = None,
    lc0_path: str | None = None,
    lc0_args: list[str] | None = None,
    lc0_weights: str | None = None,
    syzygy_dir: str | None = None,
    log_all: bool = False,
) -> None:
    txt = base_config.read_text(encoding="utf-8")
    txt = set_section_key(txt, "data", "stage_dir", json.dumps(stage_rel))
    if log_all:
        txt = set_section_key(txt, "data", "log_all", "true")
    if fusion_mode is not None:
        txt = set_section_key(txt, "fusion", "mode", json.dumps(fusion_mode))
    if lc0_enabled is None and fusion_mode == "stockfish_only":
        lc0_enabled = False
    if lc0_enabled is not None:
        txt = set_section_key(txt, "engines.lc0", "enabled", "true" if lc0_enabled else "false")
    if ranker_enabled is not None:
        txt = set_section_key(txt, "ranker", "enabled", "true" if ranker_enabled else "false")
    if ranker_weight is not None:
        txt = set_section_key(txt, "ranker", "weight_ranker", str(ranker_weight))
    if ranker_threshold is not None:
        txt = set_section_key(txt, "ranker", "confidence_fallback_threshold", str(ranker_threshold))
    if ranker_model is not None:
        txt = set_section_key(txt, "ranker", "model", json.dumps(ranker_model))
    if sf_threads is not None:
        txt = set_section_key(txt, "engines.stockfish", "threads", str(sf_threads))
    if sf_hash is not None:
        txt = set_section_key(txt, "engines.stockfish", "hash_mb", str(sf_hash))
    if sf_path is not None:
        txt = set_section_key(txt, "engines.stockfish", "path", json.dumps(sf_path))
    if lc0_path is not None:
        txt = set_section_key(txt, "engines.lc0", "path", json.dumps(lc0_path))
    if lc0_args is not None:
        txt = set_section_key(txt, "engines.lc0", "args", toml_array(lc0_args))
    if lc0_weights is not None:
        txt = set_section_key(txt, "engines.lc0", "weights", json.dumps(lc0_weights))
    if syzygy_dir is not None:
        txt = set_section_key(txt, "fusion", "syzygy_dir", json.dumps(syzygy_dir))
    tmp_cfg.parent.mkdir(parents=True, exist_ok=True)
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
    p0 = 1.0 / (1.0 + 10.0 ** (-elo0 / 400.0))
    p1 = 1.0 / (1.0 + 10.0 ** (-elo1 / 400.0))
    eff_n = max(1.0, n * (1.0 - d / n))
    p_obs = max(1e-6, min(1.0 - 1e-6, (w + 0.5 * d) / n))
    llr = eff_n * (
        (p_obs - p1) * math.log(p0 / p1)
        + (1.0 - p_obs) * math.log((1.0 - p0) / (1.0 - p1))
    )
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
    ap.add_argument(
        "--matchup",
        choices=["maxxen_vs_sf", "maxxen_vs_lc0", "ablation_ranker", "sf_baseline"],
        required=True,
    )
    ap.add_argument("--games", type=int, default=20)
    ap.add_argument("--concurrency", type=int, default=1)
    ap.add_argument("--tc", default="10+0.1")
    ap.add_argument("--st", type=float, default=0.0, help="Fixed seconds per move (overrides --tc)")
    ap.add_argument("--timemargin", type=int, default=5000)
    ap.add_argument("--book", default=str(DEV_BOOK))
    ap.add_argument("--elo0", type=float, default=0.0)
    ap.add_argument("--elo1", type=float, default=10.0)
    ap.add_argument("--alpha", type=float, default=0.05)
    ap.add_argument("--beta", type=float, default=0.05)
    ap.add_argument("--fusion-mode", default="hybrid")
    ap.add_argument("--ranker-enabled", action="store_true", default=True)
    ap.add_argument("--ranker-weight", type=float, default=0.25)
    ap.add_argument("--ranker-threshold", type=float, default=0.25)
    ap.add_argument("--ranker-model", default=None)
    ap.add_argument("--sf-threads", type=int, default=2)
    ap.add_argument("--sf-hash", type=int, default=128)
    ap.add_argument("--lc0-threads", type=int, default=2)
    ap.add_argument("--lc0-minibatch", type=int, default=16)
    ap.add_argument("--lc0-option-multipv", type=int, default=0)
    ap.add_argument("--lc0-backend", default="onnx-cpu")
    ap.add_argument("--lc0-args-csv", default=None)
    ap.add_argument("--lc0-weights", default=str(HOME / "engines" / "lc0" / "t1-256x10-distilled-swa-2432500.pb.gz"))
    ap.add_argument("--cutechess", default=str(CUTECHESS))
    ap.add_argument("--maxxen-exe", default=str(MAXXEN_EXE))
    ap.add_argument("--sf-exe", default=str(SF_EXE))
    ap.add_argument("--lc0-exe", default=str(LC0_EXE))
    ap.add_argument("--base-config", default=str(BASE_CONFIG))
    ap.add_argument("--syzygy-dir", default=None)
    ap.add_argument("--log-all", action="store_true")
    ap.add_argument("--debug", action="store_true")
    ap.add_argument("--stage-lake", action="store_true")
    ap.add_argument("--lake-script", default=str(LAKE_SYNC))
    args = ap.parse_args()

    out_dir = HOME / "bench" / "results" / args.name
    out_dir.mkdir(parents=True, exist_ok=True)
    # For non-Windows/Kaggle runs, keep results in cwd/results/<name> if HOME/bench lacks cutechess?
    pgn = out_dir / f"{args.name}.pgn"
    pgn.unlink(missing_ok=True)

    base_config = Path(args.base_config)
    maxxen_exe = Path(args.maxxen_exe)
    sf_exe = Path(args.sf_exe)
    lc0_exe = Path(args.lc0_exe)
    lc0_args = (
        [x.strip() for x in args.lc0_args_csv.split(",") if x.strip()]
        if args.lc0_args_csv
        else [f"--backend={args.lc0_backend}", f"--weights={args.lc0_weights}"]
    )
    # Ensure weights flag present for maxxen config when args-csv has no --weights.
    cfg_lc0_args = list(lc0_args)
    if not any(a.startswith("--weights") for a in cfg_lc0_args) and args.lc0_weights:
        cfg_lc0_args.append(f"--weights={args.lc0_weights}")

    cmd = [args.cutechess]
    tmp_cfgs: list[Path] = []
    if args.matchup == "maxxen_vs_sf":
        cfg_a = out_dir / "maxxen_a.toml"
        make_config(
            cfg_a,
            f"bench/results/{args.name}/stage_a",
            base_config=base_config,
            fusion_mode=args.fusion_mode,
            ranker_enabled=args.ranker_enabled,
            ranker_weight=args.ranker_weight,
            ranker_threshold=args.ranker_threshold,
            ranker_model=args.ranker_model,
            sf_threads=args.sf_threads,
            sf_hash=args.sf_hash,
            sf_path=str(sf_exe),
            lc0_path=str(lc0_exe),
            lc0_args=cfg_lc0_args,
            syzygy_dir=args.syzygy_dir,
            log_all=args.log_all,
        )
        tmp_cfgs.append(cfg_a)
        cmd += [
            "-engine", f"cmd={maxxen_exe}", f"dir={maxxen_exe.parent}", "name=Maxxen",
            f"stderr={out_dir / 'maxxen_stderr.log'}",
            "arg=--config", f"arg={cfg_a}",
            "-engine", f"cmd={sf_exe}", f"dir={sf_exe.parent}", "name=Stockfish19",
            f"stderr={out_dir / 'sf_stderr.log'}",
            f"option.Threads={args.sf_threads}", f"option.Hash={args.sf_hash}",
        ]
    elif args.matchup == "maxxen_vs_lc0":
        cfg_a = out_dir / "maxxen_a.toml"
        make_config(
            cfg_a,
            f"bench/results/{args.name}/stage_a",
            base_config=base_config,
            fusion_mode=args.fusion_mode,
            ranker_enabled=args.ranker_enabled,
            ranker_weight=args.ranker_weight,
            ranker_threshold=args.ranker_threshold,
            ranker_model=args.ranker_model,
            sf_threads=args.sf_threads,
            sf_hash=args.sf_hash,
            sf_path=str(sf_exe),
            lc0_path=str(lc0_exe),
            lc0_args=cfg_lc0_args,
            syzygy_dir=args.syzygy_dir,
            log_all=args.log_all,
        )
        tmp_cfgs.append(cfg_a)
        eng_b = [
            "-engine", f"cmd={lc0_exe}", f"dir={lc0_exe.parent}", "name=Lc0CUDA",
        ]
        for a in lc0_args:
            eng_b.append(f"arg={a}")
        eng_b += [
            f"option.Threads={args.lc0_threads}",
            f"option.MiniBatchSize={args.lc0_minibatch}",
        ]
        if args.lc0_option_multipv > 0:
            eng_b.append(f"option.MultiPV={args.lc0_option_multipv}")
        cmd += [
            "-engine", f"cmd={maxxen_exe}", f"dir={maxxen_exe.parent}", "name=Maxxen",
            f"stderr={out_dir / 'maxxen_stderr.log'}",
            "arg=--config", f"arg={cfg_a}",
            *eng_b,
        ]
    elif args.matchup == "ablation_ranker":
        cfg_a = out_dir / "maxxen_ranker.toml"
        cfg_b = out_dir / "maxxen_noranker.toml"
        make_config(
            cfg_a, f"bench/results/{args.name}/stage_a",
            base_config=base_config,
            fusion_mode=args.fusion_mode, ranker_enabled=True,
            ranker_weight=args.ranker_weight, ranker_threshold=args.ranker_threshold,
            ranker_model=args.ranker_model,
            sf_threads=args.sf_threads, sf_hash=args.sf_hash,
            sf_path=str(sf_exe), lc0_path=str(lc0_exe), lc0_args=cfg_lc0_args,
            syzygy_dir=args.syzygy_dir, log_all=args.log_all,
        )
        make_config(
            cfg_b, f"bench/results/{args.name}/stage_b",
            base_config=base_config,
            fusion_mode=args.fusion_mode, ranker_enabled=False,
            ranker_weight=args.ranker_weight, ranker_threshold=args.ranker_threshold,
            ranker_model=args.ranker_model,
            sf_threads=args.sf_threads, sf_hash=args.sf_hash,
            sf_path=str(sf_exe), lc0_path=str(lc0_exe), lc0_args=cfg_lc0_args,
            syzygy_dir=args.syzygy_dir, log_all=args.log_all,
        )
        tmp_cfgs += [cfg_a, cfg_b]
        cmd += [
            "-engine", f"cmd={maxxen_exe}", f"dir={maxxen_exe.parent}", "name=MaxxenRanker",
            f"stderr={out_dir / 'maxxen_ranker_stderr.log'}",
            "arg=--config", f"arg={cfg_a}",
            "-engine", f"cmd={maxxen_exe}", f"dir={maxxen_exe.parent}", "name=MaxxenNoRanker",
            f"stderr={out_dir / 'maxxen_noranker_stderr.log'}",
            "arg=--config", f"arg={cfg_b}",
        ]
    else:
        cfg_a = out_dir / "maxxen_sf.toml"
        make_config(
            cfg_a, f"bench/results/{args.name}/stage_a",
            base_config=base_config,
            fusion_mode="stockfish_only",
            ranker_enabled=args.ranker_enabled,
            ranker_weight=args.ranker_weight,
            ranker_threshold=args.ranker_threshold,
            ranker_model=args.ranker_model,
            sf_threads=args.sf_threads, sf_hash=args.sf_hash,
            sf_path=str(sf_exe), lc0_path=str(lc0_exe), lc0_args=cfg_lc0_args,
            syzygy_dir=args.syzygy_dir, log_all=args.log_all,
        )
        tmp_cfgs.append(cfg_a)
        cmd += [
            "-engine", f"cmd={maxxen_exe}", f"dir={maxxen_exe.parent}", "name=MaxxenSF",
            f"stderr={out_dir / 'maxxen_sf_stderr.log'}",
            "arg=--config", f"arg={cfg_a}",
            "-engine", f"cmd={sf_exe}", f"dir={sf_exe.parent}", "name=Stockfish19",
            f"stderr={out_dir / 'sf_stderr.log'}",
            f"option.Threads={args.sf_threads}", f"option.Hash={args.sf_hash}",
        ]

    if args.st > 0:
        each_time = ["-each", "proto=uci", f"st={args.st}", f"timemargin={args.timemargin}"]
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
    if args.debug:
        cmd += ["-debug", "all"]

    t0 = time.time()
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=72000)
    elapsed = round(time.time() - t0, 2)
    out = (proc.stdout or "") + "\n" + (proc.stderr or "")
    (out_dir / "cutechess.log").write_text(out, encoding="utf-8")

    pgn_text = pgn.read_text(encoding="utf-8", errors="replace") if pgn.is_file() else ""
    results = re.findall(r'\[Result "([^"]+)"\]', pgn_text)
    w = results.count("1-0")
    l = results.count("0-1")
    d = results.count("1/2-1/2")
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
    sprt_lines = [ln for ln in out.splitlines() if "SPRT" in ln or "LLR" in ln or "Finished match" in ln]
    report = {
        "name": args.name,
        "matchup": args.matchup,
        "elapsed_sec": elapsed,
        "returncode": proc.returncode,
        "tc": tc_label,
        "games_requested": args.games,
        "pgn_games": len(results),
        "engine_a": "Maxxen" if args.matchup in ("maxxen_vs_sf", "maxxen_vs_lc0") else ("MaxxenRanker" if args.matchup == "ablation_ranker" else "MaxxenSF"),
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

    if args.stage_lake and pgn.is_file() and Path(args.lake_script).is_file():
        manifest_id = f"sprt-{args.name}"
        r1 = subprocess.run(
            [sys.executable, args.lake_script, "--src", str(pgn),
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
