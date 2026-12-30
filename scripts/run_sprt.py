#!/usr/bin/env python3
"""Run CuteChess CLI SPRT matches for MAXXEN 1.0.0 and archive PGN/report to H:."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import random
import re
import subprocess
import sys
import time
from pathlib import Path

HOME = Path(os.environ.get("MAXXEN_HOME", r"D:\MAXXENCHESS" if os.name == "nt" else "/tmp/maxxen_home"))
CUTECHESS = HOME / "bench" / "cutechess" / "cutechess-1.5.1-win64" / "cutechess-cli.exe"
MAXXEN_EXE = HOME / "build" / "maxxen-1.0.0.exe"
SF_EXE = HOME / "engines" / "stockfish-19" / "stockfish.exe"
TRI_EXE = HOME / "engines" / "triumviratus" / "Triumviratus_9.0_windows_universal.exe"
LC0_EXE = HOME / "engines" / "lc0" / "onnx-dml" / "lc0.exe"
BASE_CONFIG = HOME / "config" / "maxxen.toml"
GPU_CONFIG = HOME / "config" / "maxxen_gpu.toml"
DEFAULT_BOOK = HOME / "bench" / "books" / "UHO_Lichess_4852_v1.epd"
DEV_BOOK = HOME / "bench" / "books" / "dev_16.epd"
UHO200_BOOK = HOME / "bench" / "books" / "uho_200.epd"
LAKE_SYNC = HOME / "scripts" / "lake_sync.py"
DEFAULT_LC0_WEIGHTS = HOME / "engines" / "lc0" / "t1-256x10-distilled-swa-2432500.pb.gz"

SUMMARY_SECTIONS = {"engine", "engines.stockfish", "engines.lc0", "engines.triumviratus", "fusion", "ranker"}
SUMMARY_KEYS = {
    ("engine", "primary"),
    ("engine", "move_overhead_ms"),
    ("engine", "auto_thread_profile"),
    ("engine", "auto_8t_min_threads"),
    ("engine", "auto_sf_4t_threads"),
    ("engine", "auto_sf_8t_threads"),
    ("engine", "auto_sf_multipv"),
    ("engines.stockfish", "enabled"),
    ("engines.stockfish", "path"),
    ("engines.stockfish", "eval_file"),
    ("engines.stockfish", "threads"),
    ("engines.stockfish", "hash_mb"),
    ("engines.stockfish", "multipv"),
    ("engines.stockfish", "move_overhead_ms"),
    ("engines.stockfish", "search_grace_ms"),
    ("engines.stockfish", "syzygy_dir"),
    ("engines.stockfish", "syzygy_pieces"),
    ("engines.stockfish", "syzygy_probe_depth"),
    ("engines.stockfish", "syzygy_50move_rule"),
    ("engines.lc0", "enabled"),
    ("engines.lc0", "args"),
    ("engines.lc0", "weights"),
    ("engines.lc0", "threads"),
    ("engines.lc0", "multipv"),
    ("engines.lc0", "minibatch_size"),
    ("engines.lc0", "move_overhead_ms"),
    ("engines.lc0", "ready_timeout_ms"),
    ("engines.lc0", "search_grace_ms"),
    ("engines.lc0", "syzygy_dir"),
    ("engines.lc0", "syzygy_probe_depth"),
    ("engines.lc0", "syzygy_50move_rule"),
    ("engines.triumviratus", "enabled"),
    ("engines.triumviratus", "path"),
    ("engines.triumviratus", "eval_file"),
    ("engines.triumviratus", "threads"),
    ("engines.triumviratus", "hash_mb"),
    ("engines.triumviratus", "multipv"),
    ("engines.triumviratus", "move_overhead_ms"),
    ("engines.triumviratus", "ready_timeout_ms"),
    ("engines.triumviratus", "search_grace_ms"),
    ("engines.triumviratus", "syzygy_dir"),
    ("engines.triumviratus", "syzygy_pieces"),
    ("engines.triumviratus", "syzygy_probe_depth"),
    ("engines.triumviratus", "syzygy_50move_rule"),
    ("fusion", "mode"),
    ("fusion", "disagreement_eval_gap_cp"),
    ("fusion", "consensus_early_stop"),
    ("fusion", "use_sf_wdl"),
    ("fusion", "use_lc0_cp"),
    ("fusion", "use_tri_wdl"),
    ("fusion", "missing_penalty"),
    ("fusion", "missing_penalty_clamp"),
    ("fusion", "sf_mpv1_compat"),
    ("fusion", "sf_mpv1_trust_penalty"),
    ("fusion", "sf_mpv1_trust_cp"),
    ("fusion", "tactical_margin_cp"),
    ("fusion", "tactical_floor_cp"),
    ("fusion", "w_sf_opening"),
    ("fusion", "w_lc0_opening"),
    ("fusion", "w_sf_middlegame"),
    ("fusion", "w_lc0_middlegame"),
    ("fusion", "w_sf_tactical"),
    ("fusion", "w_lc0_tactical"),
    ("fusion", "w_sf_endgame"),
    ("fusion", "w_lc0_endgame"),
    ("fusion", "w_tri_opening"),
    ("fusion", "w_tri_middlegame"),
    ("fusion", "w_tri_tactical"),
    ("fusion", "w_tri_endgame"),
    ("fusion", "tri_missing_penalty"),
    ("fusion", "tri_agreement_bonus"),
    ("fusion", "tri_ranker_compat"),
    ("fusion", "syzygy_dir"),
    ("fusion", "syzygy_pieces"),
    ("ranker", "enabled"),
    ("ranker", "model"),
    ("ranker", "weight_ranker"),
    ("ranker", "confidence_fallback_threshold"),
}


def toml_array(items: list[str]) -> str:
    return "[" + ", ".join(json.dumps(x) for x in items) + "]"


def set_section_key(txt: str, section: str, key: str, literal: str) -> str:
    """Set key = literal inside [section], appending the key if missing."""
    lines = txt.splitlines()
    sec_end = len(lines)
    found_sec = False
    for i, line in enumerate(lines):
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            if found_sec:
                sec_end = i
                break
            if s[1:-1] == section:
                found_sec = True
        elif found_sec and re.match(rf"^\s*{re.escape(key)}\s*=", line):
            lines[i] = f"{key} = {literal}"
            return "\n".join(lines) + "\n"
    if found_sec:
        lines.insert(sec_end, f"{key} = {literal}")
    else:
        if lines and lines[-1].strip():
            lines.append("")
        lines.append(f"[{section}]")
        lines.append(f"{key} = {literal}")
    return "\n".join(lines) + "\n"


def _strip_comment(line: str) -> str:
    in_quote = False
    escaped = False
    for i, ch in enumerate(line):
        if escaped:
            escaped = False
            continue
        if ch == "\\" and in_quote:
            escaped = True
        elif ch == '"':
            in_quote = not in_quote
        elif ch == "#" and not in_quote:
            return line[:i]
    return line


def parse_toml_kv(txt: str) -> dict[tuple[str, str], str]:
    """Parse simple TOML-lite text into {(section, key): raw_value_literal}."""
    out: dict[tuple[str, str], str] = {}
    section = ""
    for raw in txt.splitlines():
        line = _strip_comment(raw).strip()
        if not line:
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip()
            continue
        if "=" in line:
            key, val = line.split("=", 1)
            out[(section, key.strip())] = val.strip()
    return out


def merge_toml_text(base_txt: str, overlays: list[str]) -> str:
    """Overlay section.key assignments from TOML-lite strings onto base_txt."""
    txt = base_txt
    for ov in overlays:
        kv = parse_toml_kv(ov)
        for (section, key), literal in kv.items():
            if section:
                txt = set_section_key(txt, section, key, literal)
    return txt


def read_toml_literal(txt: str, section: str, key: str, default: str | None = None) -> str | None:
    kv = parse_toml_kv(txt)
    return kv.get((section, key), default)


def effective_config_summary(cfg_path: Path) -> dict[str, dict[str, str]]:
    if not cfg_path.is_file():
        return {}
    kv = parse_toml_kv(cfg_path.read_text(encoding="utf-8"))
    out: dict[str, dict[str, str]] = {}
    for (section, key), val in kv.items():
        if section not in SUMMARY_SECTIONS:
            continue
        if (section, key) not in SUMMARY_KEYS:
            continue
        out.setdefault(section, {})[key] = val
    return out


def resolve_home_path(raw: str) -> str:
    if not raw:
        return ""
    expanded = raw.replace("${MAXXEN_HOME}", str(HOME))
    p = Path(expanded)
    if not p.is_absolute():
        p = HOME / p
    try:
        return str(p.resolve(strict=False))
    except Exception:
        return str(p)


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
    sf_eval_file: str | None = None,
    tri_enabled: bool | None = None,
    tri_threads: int | None = None,
    tri_hash: int | None = None,
    tri_multipv: int | None = None,
    tri_path: str | None = None,
    tri_eval_file: str | None = None,
    tri_move_overhead_ms: int | None = None,
    lc0_path: str | None = None,
    lc0_args: list[str] | None = None,
    lc0_weights: str | None = None,
    syzygy_dir: str | None = None,
    log_all: bool = False,
    sf_multipv: int | None = None,
    lc0_multipv: int | None = None,
    lc0_threads: int | None = None,
    lc0_minibatch: int | None = None,
    lc0_move_overhead_ms: int | None = None,
    lc0_syzygy_dir: str | None = None,
    merge_configs: list[Path] | None = None,
    overrides: dict[str, str] | None = None,
) -> None:
    txt = base_config.read_text(encoding="utf-8")
    if merge_configs:
        txt = merge_toml_text(txt, [Path(p).read_text(encoding="utf-8") for p in merge_configs])
    if overrides:
        for full_key, literal in overrides.items():
            if "." not in full_key:
                raise ValueError(f"override key must be section.key: {full_key}")
            section, key = full_key.rsplit(".", 1)
            txt = set_section_key(txt, section, key, literal)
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
    if sf_multipv is not None:
        txt = set_section_key(txt, "engines.stockfish", "multipv", str(sf_multipv))
    if sf_path is not None:
        txt = set_section_key(txt, "engines.stockfish", "path", json.dumps(sf_path))
    if sf_eval_file is not None:
        txt = set_section_key(txt, "engines.stockfish", "eval_file", json.dumps(sf_eval_file))
    if tri_enabled is not None:
        txt = set_section_key(txt, "engines.triumviratus", "enabled", "true" if tri_enabled else "false")
    if tri_threads is not None:
        txt = set_section_key(txt, "engines.triumviratus", "threads", str(tri_threads))
    if tri_hash is not None:
        txt = set_section_key(txt, "engines.triumviratus", "hash_mb", str(tri_hash))
    if tri_multipv is not None:
        txt = set_section_key(txt, "engines.triumviratus", "multipv", str(tri_multipv))
    if tri_path is not None:
        txt = set_section_key(txt, "engines.triumviratus", "path", json.dumps(tri_path))
    if tri_eval_file is not None:
        txt = set_section_key(txt, "engines.triumviratus", "eval_file", json.dumps(tri_eval_file))
    if tri_move_overhead_ms is not None:
        txt = set_section_key(txt, "engines.triumviratus", "move_overhead_ms", str(tri_move_overhead_ms))
    if lc0_path is not None:
        txt = set_section_key(txt, "engines.lc0", "path", json.dumps(lc0_path))
    if lc0_args is not None:
        txt = set_section_key(txt, "engines.lc0", "args", toml_array(lc0_args))
    if lc0_weights is not None:
        txt = set_section_key(txt, "engines.lc0", "weights", json.dumps(lc0_weights))
    if lc0_threads is not None:
        txt = set_section_key(txt, "engines.lc0", "threads", str(lc0_threads))
    if lc0_multipv is not None:
        txt = set_section_key(txt, "engines.lc0", "multipv", str(lc0_multipv))
    if lc0_minibatch is not None:
        txt = set_section_key(txt, "engines.lc0", "minibatch_size", str(lc0_minibatch))
    if lc0_move_overhead_ms is not None:
        txt = set_section_key(txt, "engines.lc0", "move_overhead_ms", str(lc0_move_overhead_ms))
    if lc0_syzygy_dir is not None:
        txt = set_section_key(txt, "engines.lc0", "syzygy_dir", json.dumps(lc0_syzygy_dir))
    if syzygy_dir is not None:
        txt = set_section_key(txt, "fusion", "syzygy_dir", json.dumps(syzygy_dir))
    tmp_cfg.parent.mkdir(parents=True, exist_ok=True)
    tmp_cfg.write_text(txt, encoding="utf-8")


def compute_cutechess_sprt_llr(
    w: int, d: int, l: int, elo0: float, elo1: float, alpha: float, beta: float
) -> tuple[float, float, float]:
    """Reproduce CuteChess 1.5.1 BayesElo SPRT LLR (projects/lib/src/sprt.cpp).

    Uses a Jeffreys/Dirichlet(0.5,0.5,0.5) +0.5 regularization prior on W/D/L,
    estimates BayesElo and drawElo from the regularized sample, then computes
    the trinomial log-likelihood ratio between H0 (elo0) and H1 (elo1).
    Returns (llr, lower_bound, upper_bound).
    """
    wins = w + 0.5
    losses = l + 0.5
    draws = d + 0.5
    total = wins + losses + draws
    p_win = wins / total
    p_loss = losses / total
    # BayesElo(p) in CuteChess: elo and drawElo estimated out of sample
    draw_elo = 200.0 * math.log10(((1.0 - p_loss) / p_loss) * ((1.0 - p_win) / p_win))
    x = 10.0 ** (-draw_elo / 400.0)
    scale = 4.0 * x / ((1.0 + x) * (1.0 + x))

    def probs(elo: float) -> tuple[float, float, float]:
        e = elo / scale
        pw = 1.0 / (1.0 + 10.0 ** ((draw_elo - e) / 400.0))
        pl = 1.0 / (1.0 + 10.0 ** ((draw_elo + e) / 400.0))
        return pw, pl, 1.0 - pw - pl

    pw0, pl0, pd0 = probs(elo0)
    pw1, pl1, pd1 = probs(elo1)
    llr = (
        wins * math.log(pw1 / pw0)
        + losses * math.log(pl1 / pl0)
        + draws * math.log(pd1 / pd0)
    )
    lower = math.log(beta / (1.0 - alpha))
    upper = math.log((1.0 - beta) / alpha)
    return llr, lower, upper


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
    llr, lower, upper = compute_cutechess_sprt_llr(w, d, l, elo0, elo1, alpha, beta)
    elo_center = 0.5 * (elo0 + elo1)
    return {
        "games": n,
        "wins": w,
        "draws": d,
        "losses": l,
        "score": round(score, 6),
        "elo_est": round(elo, 2),
        "elo_ci95": [round(elo_lo, 2), round(elo_hi, 2)],
        "llr_wald_approx": round(llr, 4),
        "llr_bayeselo_sprt": round(llr, 6),
        "llr_method": "cutechess_bayeselo_sprt",
        "llr_bounds": [round(lower, 3), round(upper, 3)],
        "llr_center_elo": elo_center,
    }


def _as_int(val: str | None, default: int) -> int:
    if val is None:
        return default
    try:
        return int(val)
    except Exception:
        try:
            return int(float(val))
        except Exception:
            return default


def _as_float(val: str | None, default: float) -> float:
    if val is None:
        return default
    try:
        return float(val)
    except Exception:
        return default


def _parse_opp_sf_option(spec: str) -> tuple[str, str]:
    if "=" not in spec:
        raise ValueError(f"invalid --opp-sf-option (expected KEY=VALUE): {spec}")
    k, v = spec.split("=", 1)
    k = k.strip()
    if not k:
        raise ValueError(f"invalid --opp-sf-option (empty key): {spec}")
    return k, v.strip()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument(
        "--matchup",
        choices=["maxxen_vs_sf", "maxxen_vs_lc0", "maxxen_vs_tri", "maxxen_vs_opp", "ablation_ranker", "sf_baseline", "sf_vs_lc0"],
        required=True,
    )
    ap.add_argument("--games", type=int, default=20)
    ap.add_argument("--concurrency", type=int, default=1)
    ap.add_argument("--tc", default="10+0.1")
    ap.add_argument("--st", type=float, default=0.0, help="Fixed seconds per move (overrides --tc)")
    ap.add_argument("--timemargin", type=int, default=5000)
    ap.add_argument("--thread-budget", type=int, default=None, help="Pass --thread-budget N to Maxxen (for auto_thread_profile configs)")
    ap.add_argument("--book", default=str(DEV_BOOK))
    ap.add_argument("--openings-seed", type=int, default=None, help="Deterministic shuffle seed for --book (Random(seed).shuffle(indices), same as Kaggle kernel)")
    ap.add_argument("--openings-slice-start", type=int, default=0, help="Start index into book lines (after optional shuffle)")
    ap.add_argument("--openings-slice-count", type=int, default=0, help="Number of openings in slice (0 = ceil(games/2) for paired colors)")
    ap.add_argument("--elo0", type=float, default=0.0)
    ap.add_argument("--elo1", type=float, default=10.0)
    ap.add_argument("--alpha", type=float, default=0.05)
    ap.add_argument("--beta", type=float, default=0.05)
    ap.add_argument("--fusion-mode", default=argparse.SUPPRESS)
    ap.add_argument("--lc0-enabled", action="store_true", default=argparse.SUPPRESS, help="Enable internal Maxxen Lc0")
    ap.add_argument("--no-lc0-enabled", action="store_false", dest="lc0_enabled", default=argparse.SUPPRESS, help="Disable internal Maxxen Lc0 (SF-only hybrid fusion)")
    ap.add_argument("--sf-only", action="store_true", help="SF-only hybrid run: disable internal Lc0 while keeping fusion/ranker/Syzygy (unless --fusion-mode stockfish_only)")
    ap.add_argument("--ranker-enabled", action="store_true", default=argparse.SUPPRESS)
    ap.add_argument("--no-ranker-enabled", action="store_false", dest="ranker_enabled", default=argparse.SUPPRESS)
    ap.add_argument("--no-ranker", action="store_false", dest="ranker_enabled", default=argparse.SUPPRESS, help="Alias for --no-ranker-enabled (valid with SF-only/ranker-off profiles)")
    ap.add_argument("--ranker-weight", type=float, default=argparse.SUPPRESS)
    ap.add_argument("--ranker-threshold", type=float, default=argparse.SUPPRESS)
    ap.add_argument("--ranker-model", default=argparse.SUPPRESS)
    ap.add_argument("--sf-threads", type=int, default=argparse.SUPPRESS)
    ap.add_argument("--sf-hash", type=int, default=argparse.SUPPRESS)
    ap.add_argument("--sf-multipv", type=int, default=argparse.SUPPRESS, help="Internal Maxxen Stockfish MultiPV")
    ap.add_argument("--tri-enabled", action="store_true", dest="tri_enabled", default=argparse.SUPPRESS, help="Enable internal Maxxen Triumviratus")
    ap.add_argument("--no-tri-enabled", action="store_false", dest="tri_enabled", default=argparse.SUPPRESS, help="Disable internal Maxxen Triumviratus")
    ap.add_argument("--tri-threads", type=int, default=argparse.SUPPRESS, help="Internal Maxxen Triumviratus Threads")
    ap.add_argument("--tri-hash", type=int, default=argparse.SUPPRESS, help="Internal Maxxen Triumviratus Hash MB")
    ap.add_argument("--tri-multipv", type=int, default=argparse.SUPPRESS, help="Internal Maxxen Triumviratus MultiPV")
    ap.add_argument("--tri-move-overhead-ms", type=int, default=None, help="Internal Maxxen Triumviratus move_overhead_ms")
    ap.add_argument("--tri-eval-file", default=None, help="Optional NNUE EvalFile path for internal Maxxen Triumviratus")
    ap.add_argument("--opp-sf-threads", type=int, default=None, help="Opponent Stockfish Threads option (default: same as internal --sf-threads)")
    ap.add_argument("--opp-sf-hash", type=int, default=None, help="Opponent Stockfish Hash option (default: same as internal --sf-hash)")
    ap.add_argument("--opp-sf-option", action="append", default=[], help="Opponent Stockfish UCI option KEY=VALUE (repeatable)")
    ap.add_argument("--opp-syzygy-dir", default=None, help="Syzygy tablebase directory for opponent engine")
    ap.add_argument("--lc0-threads", type=int, default=argparse.SUPPRESS, help="Opponent Lc0 Threads option (default 2)")
    ap.add_argument("--lc0-minibatch", type=int, default=argparse.SUPPRESS, help="Opponent Lc0 MinibatchSize option (default 16)")
    ap.add_argument("--lc0-multipv", type=int, default=argparse.SUPPRESS, help="Internal Maxxen Lc0 MultiPV")
    ap.add_argument("--lc0-cfg-threads", type=int, default=argparse.SUPPRESS, help="Internal Maxxen Lc0 Threads config")
    ap.add_argument("--lc0-cfg-minibatch", type=int, default=argparse.SUPPRESS, help="Internal Maxxen Lc0 MinibatchSize config")
    ap.add_argument("--lc0-cfg-move-overhead-ms", type=int, default=None, help="Internal Maxxen Lc0 move_overhead_ms config (-1=unset/compat; 30=recommended for 1s/move)")
    ap.add_argument("--lc0-syzygy-dir", default=None, help="Internal Maxxen Lc0 SyzygyPath config (engines.lc0.syzygy_dir)")
    ap.add_argument("--lc0-arg", action="append", default=[], help="Extra Lc0 CLI arg for internal Maxxen Lc0 (repeatable; e.g. --lc0-arg=--backend=multiplexing)")
    ap.add_argument("--lc0-backend-opts", default=None, help="Internal Maxxen Lc0 --backend-opts value; implies --backend=multiplexing unless overridden")
    ap.add_argument("--lc0-option-multipv", type=int, default=argparse.SUPPRESS, help="Opponent Lc0 MultiPV option (0 = leave default)")
    ap.add_argument("--opp-lc0-option", action="append", default=[], help="Opponent Lc0 UCI option KEY=VALUE (repeatable)")
    ap.add_argument("--opp-lc0-move-overhead-ms", type=int, default=None, help="Opponent Lc0 MoveOverheadMs UCI option (e.g. 30 for fair vs-Lc0 matches)")
    ap.add_argument("--lc0-backend", default=argparse.SUPPRESS, help="Lc0 backend flag override (default: from base/merged config)")
    ap.add_argument("--lc0-args-csv", default=None)
    ap.add_argument("--lc0-weights", default=argparse.SUPPRESS, help="Lc0 weights override (default: from base/merged config)")
    ap.add_argument("--cutechess", default=str(CUTECHESS))
    ap.add_argument("--maxxen-exe", default=str(MAXXEN_EXE))
    ap.add_argument("--sf-exe", default=str(SF_EXE))
    ap.add_argument("--internal-sf-exe", default=None, help="Optional separate Stockfish binary/wrapper for internal Maxxen SF (e.g. SF dev); --sf-exe remains opponent")
    ap.add_argument("--sf-eval-file", default=None, help="Optional NNUE EvalFile path for internal Maxxen Stockfish (e.g. nn-36f9fbc7c134.nnue)")
    ap.add_argument("--internal-tri-exe", default=None, help="Optional Triumviratus binary for internal Maxxen Triumviratus (e.g. Linux Tri 9.0 variant)")
    ap.add_argument("--opp-exe", default=None, help="Optional generic opponent executable (overrides default opponent for maxxen_vs_sf/maxxen_vs_tri/maxxen_vs_opp)")
    ap.add_argument("--opp-name", default=None, help="Optional display name for generic/Triumviratus opponent")
    ap.add_argument("--opp-file", default=None, help="Optional NNUE EvalFile path for generic/Triumviratus opponent")
    ap.add_argument("--lc0-exe", default=str(LC0_EXE))
    ap.add_argument("--internal-lc0-exe", default=None, help="Optional separate Lc0 binary/wrapper for internal Maxxen Lc0 (e.g. CUDA_VISIBLE_DEVICES=0 wrapper)")
    ap.add_argument("--opp-lc0-exe", default=None, help="Optional separate Lc0 binary/wrapper for opponent Lc0 (e.g. CUDA_VISIBLE_DEVICES=1 wrapper)")
    ap.add_argument("--base-config", default=str(BASE_CONFIG), help="Base TOML config (or comma-separated base,overlay1,...)")
    ap.add_argument("--merge-config", action="append", default=[], help="Merge additional TOML config/profile file(s) onto --base-config (repeatable)")
    ap.add_argument("--syzygy-dir", default=argparse.SUPPRESS, help="Syzygy tablebase directory for Maxxen fusion/SF")
    ap.add_argument("--log-all", action="store_true")
    ap.add_argument("--debug", action="store_true")
    ap.add_argument("--dry-run", action="store_true", help="Generate configs/cmd and print effective summary without running CuteChess")
    ap.add_argument("--stage-lake", action="store_true")
    ap.add_argument("--lake-script", default=str(LAKE_SYNC))
    raw_argv = sys.argv[1:]
    norm_argv: list[str] = []
    i = 0
    while i < len(raw_argv):
        # Allow "--lc0-arg --backend=..." as well as "--lc0-arg=--backend=...".
        if raw_argv[i] == "--lc0-arg" and i + 1 < len(raw_argv):
            norm_argv.append("--lc0-arg=" + raw_argv[i + 1])
            i += 2
            continue
        norm_argv.append(raw_argv[i])
        i += 1
    args = ap.parse_args(norm_argv)

    out_dir = HOME / "bench" / "results" / args.name
    out_dir.mkdir(parents=True, exist_ok=True)
    pgn = out_dir / f"{args.name}.pgn"
    pgn.unlink(missing_ok=True)

    # Resolve base + overlay config chain.
    base_parts = [p.strip() for p in str(args.base_config).split(",") if p.strip()]
    if not base_parts:
        base_parts = [str(BASE_CONFIG)]
    base_config = Path(base_parts[0])
    merge_configs = [Path(p) for p in base_parts[1:]] + [Path(p) for p in args.merge_config]
    for mc in merge_configs:
        if not mc.is_file():
            raise SystemExit(f"merge config not found: {mc}")

    base_exists = base_config.is_file()
    base_txt = base_config.read_text(encoding="utf-8") if base_exists else ""
    merged_txt = merge_toml_text(base_txt, [mc.read_text(encoding="utf-8") for mc in merge_configs]) if merge_configs else base_txt
    merged_kv = parse_toml_kv(merged_txt)

    # Whether base/merge config should be respected for fields where run_sprt
    # historically applied its own defaults (threads/hash/weights/ranker config).
    custom_profile_input = bool(merge_configs) or (
        base_exists and base_config.resolve() != BASE_CONFIG.resolve()
    )

    def cfg_val(section: str, key: str, default: str | None = None) -> str | None:
        return merged_kv.get((section, key), default)

    def pick_arg(attr: str, cfg_sec: str, cfg_key: str, historical_default):
        if hasattr(args, attr):
            return getattr(args, attr)
        if custom_profile_input:
            raw = cfg_val(cfg_sec, cfg_key)
            if raw is not None:
                if isinstance(raw, str) and raw.startswith('"'):
                    try:
                        return json.loads(raw)
                    except Exception:
                        return historical_default
                if isinstance(historical_default, bool):
                    if raw in ("true", "false"):
                        return raw == "true"
                elif isinstance(historical_default, int):
                    return _as_int(raw, historical_default)
                elif isinstance(historical_default, float):
                    return _as_float(raw, historical_default)
                elif isinstance(historical_default, str):
                    return str(raw)
        return historical_default

    fusion_mode = pick_arg("fusion_mode", "fusion", "mode", "hybrid")
    lc0_enabled_cli = getattr(args, "lc0_enabled", None)
    if getattr(args, "sf_only", False) and lc0_enabled_cli is None:
        lc0_enabled_cli = False
    ranker_enabled = pick_arg("ranker_enabled", "ranker", "enabled", True)
    ranker_weight = pick_arg("ranker_weight", "ranker", "weight_ranker", 0.25)
    ranker_threshold = pick_arg("ranker_threshold", "ranker", "confidence_fallback_threshold", 0.25)
    ranker_model = pick_arg("ranker_model", "ranker", "model", None)
    sf_threads = pick_arg("sf_threads", "engines.stockfish", "threads", 2)
    sf_hash = pick_arg("sf_hash", "engines.stockfish", "hash_mb", 128)
    sf_multipv = pick_arg("sf_multipv", "engines.stockfish", "multipv", None)
    lc0_cfg_threads = pick_arg("lc0_cfg_threads", "engines.lc0", "threads", None)
    lc0_multipv = pick_arg("lc0_multipv", "engines.lc0", "multipv", None)
    lc0_cfg_minibatch = pick_arg("lc0_cfg_minibatch", "engines.lc0", "minibatch_size", None)
    lc0_cfg_move_overhead_ms = getattr(args, "lc0_cfg_move_overhead_ms", None)
    lc0_syzygy_dir = getattr(args, "lc0_syzygy_dir", None)
    syzygy_dir = pick_arg("syzygy_dir", "fusion", "syzygy_dir", None)
    tri_enabled = pick_arg("tri_enabled", "engines.triumviratus", "enabled", None)
    tri_threads = pick_arg("tri_threads", "engines.triumviratus", "threads", None)
    tri_hash = pick_arg("tri_hash", "engines.triumviratus", "hash_mb", None)
    tri_multipv = pick_arg("tri_multipv", "engines.triumviratus", "multipv", None)
    tri_move_overhead_ms = getattr(args, "tri_move_overhead_ms", None)
    tri_eval_file_effective = (
        resolve_home_path(str(args.tri_eval_file)) if getattr(args, "tri_eval_file", None) else None
    )

    # Opponent Lc0 settings (historical defaults 2 threads, minibatch 16, MultiPV 1).
    opp_lc0_threads = getattr(args, "lc0_threads", 2)
    opp_lc0_minibatch = getattr(args, "lc0_minibatch", 16)
    opp_lc0_option_multipv = getattr(args, "lc0_option_multipv", 0)
    opp_lc0_opts: dict[str, str] = {}

    def set_opp_lc0_opt(k: str, v: str) -> None:
        for existing in list(opp_lc0_opts.keys()):
            if existing.lower() == k.lower():
                del opp_lc0_opts[existing]
        opp_lc0_opts[k] = str(v)

    if getattr(args, "opp_lc0_move_overhead_ms", None) is not None:
        set_opp_lc0_opt("MoveOverheadMs", str(args.opp_lc0_move_overhead_ms))
    for spec in getattr(args, "opp_lc0_option", []):
        try:
            k, v = _parse_opp_sf_option(spec)
        except ValueError as e:
            raise SystemExit(str(e))
        set_opp_lc0_opt(k, v)
    for k, v in opp_lc0_opts.items():
        if k.lower() == "threads":
            opp_lc0_threads = _as_int(v, opp_lc0_threads)
        elif k.lower() == "minibatchsize":
            opp_lc0_minibatch = _as_int(v, opp_lc0_minibatch)
        elif k.lower() == "multipv":
            opp_lc0_option_multipv = _as_int(v, opp_lc0_option_multipv)

    # Resolve internal Lc0 backend/args/weights preserving base/merged config
    # unless overridden via CLI flags (--lc0-backend, --lc0-weights, --lc0-arg,
    # --lc0-backend-opts, --lc0-args-csv). Extra args such as --backend-opts are
    # preserved rather than clobbered.
    base_lc0_args: list[str] = []
    raw_base_args = cfg_val("engines.lc0", "args")
    if raw_base_args:
        try:
            parsed = json.loads(raw_base_args)
            if isinstance(parsed, list):
                base_lc0_args = [str(x) for x in parsed]
        except Exception:
            base_lc0_args = []
    raw_base_weights = cfg_val("engines.lc0", "weights")
    base_lc0_weights = ""
    if raw_base_weights:
        try:
            base_lc0_weights = resolve_home_path(json.loads(raw_base_weights))
        except Exception:
            base_lc0_weights = ""

    base_backend = "onnx-cpu"
    base_backend_opts: str | None = None
    base_other_lc0_args: list[str] = []
    for a in base_lc0_args:
        if a.startswith("--backend="):
            base_backend = a.split("=", 1)[1]
        elif a.startswith("--backend-opts="):
            base_backend_opts = a.split("=", 1)[1]
        elif not a.startswith("--weights"):
            base_other_lc0_args.append(a)

    explicit_lc0_backend = getattr(args, "lc0_backend", None)
    explicit_lc0_weights = getattr(args, "lc0_weights", None)
    if explicit_lc0_weights is not None:
        explicit_lc0_weights = resolve_home_path(str(explicit_lc0_weights))

    cli_lc0_args = [str(x) for x in getattr(args, "lc0_arg", [])]
    cli_backend: str | None = None
    cli_backend_opts: str | None = None
    cli_other_lc0_args: list[str] = []
    for a in cli_lc0_args:
        if a.startswith("--backend="):
            cli_backend = a.split("=", 1)[1]
        elif a.startswith("--backend-opts="):
            cli_backend_opts = a.split("=", 1)[1]
        elif a.startswith("--weights="):
            explicit_lc0_weights = resolve_home_path(a.split("=", 1)[1])
        else:
            cli_other_lc0_args.append(a)
    if args.lc0_backend_opts:
        cli_backend_opts = args.lc0_backend_opts

    if args.lc0_args_csv:
        # Legacy CSV override (exact raw args list), with CLI --lc0-arg still honored.
        raw_csv = [x.strip() for x in args.lc0_args_csv.split(",") if x.strip()]
        csv_backend: str | None = None
        csv_opts: str | None = None
        csv_weights: str | None = None
        csv_other: list[str] = []
        for a in raw_csv:
            if a.startswith("--backend="):
                csv_backend = a.split("=", 1)[1]
            elif a.startswith("--backend-opts="):
                csv_opts = a.split("=", 1)[1]
            elif a.startswith("--weights="):
                csv_weights = a.split("=", 1)[1]
            else:
                csv_other.append(a)
        effective_lc0_backend = explicit_lc0_backend or cli_backend or csv_backend or "onnx-cpu"
        effective_backend_opts = cli_backend_opts if cli_backend_opts is not None else csv_opts
        if effective_lc0_backend != "multiplexing" and cli_backend_opts is None and not args.lc0_backend_opts:
            effective_backend_opts = None
        cfg_lc0_args: list[str] = []
        if explicit_lc0_backend or cli_backend or csv_backend:
            cfg_lc0_args.append(f"--backend={explicit_lc0_backend or cli_backend or csv_backend}")
        if effective_backend_opts is not None:
            cfg_lc0_args.append(f"--backend-opts={effective_backend_opts}")
        cfg_lc0_args += csv_other
        cfg_lc0_args += cli_other_lc0_args
        effective_lc0_weights = (
            explicit_lc0_weights
            or (resolve_home_path(csv_weights) if csv_weights else "")
            or base_lc0_weights
            or str(DEFAULT_LC0_WEIGHTS)
        )
        if not any(a.startswith("--weights") for a in cfg_lc0_args):
            cfg_lc0_args.append(f"--weights={effective_lc0_weights}")
    else:
        if explicit_lc0_backend is not None:
            effective_lc0_backend = explicit_lc0_backend
        elif cli_backend is not None:
            effective_lc0_backend = cli_backend
        elif args.lc0_backend_opts and base_backend != "multiplexing":
            effective_lc0_backend = "multiplexing"
        else:
            effective_lc0_backend = base_backend

        effective_backend_opts: str | None = None
        if cli_backend_opts is not None:
            effective_backend_opts = cli_backend_opts
        elif effective_lc0_backend == "multiplexing":
            effective_backend_opts = base_backend_opts
        cfg_lc0_args = [f"--backend={effective_lc0_backend}"]
        if effective_backend_opts is not None:
            cfg_lc0_args.append(f"--backend-opts={effective_backend_opts}")
        cfg_lc0_args += base_other_lc0_args
        cfg_lc0_args += cli_other_lc0_args
        effective_lc0_weights = explicit_lc0_weights or base_lc0_weights or str(DEFAULT_LC0_WEIGHTS)
        if not any(a.startswith("--weights") for a in cfg_lc0_args):
            cfg_lc0_args.append(f"--weights={effective_lc0_weights}")
    lc0_args = list(cfg_lc0_args)
    effective_lc0_backend_opts = next(
        (a.split("=", 1)[1] for a in lc0_args if a.startswith("--backend-opts=")), None
    )

    # Opponent Stockfish options (fair-match controls).
    opp_sf_threads = args.opp_sf_threads if args.opp_sf_threads is not None else sf_threads
    opp_sf_hash = args.opp_sf_hash if args.opp_sf_hash is not None else sf_hash
    # Resolve opponent Syzygy dir to an absolute path because CuteChess launches the
    # opponent engine with dir=<sf_exe parent>; explicit "" means no opponent Syzygy.
    opp_syzygy_dir_effective = resolve_home_path(args.opp_syzygy_dir) if args.opp_syzygy_dir else ""
    opp_sf_opts: dict[str, str] = {}

    def set_opp_sf_opt(k: str, v: str) -> None:
        for existing in list(opp_sf_opts.keys()):
            if existing.lower() == k.lower():
                del opp_sf_opts[existing]
        opp_sf_opts[k] = str(v)

    set_opp_sf_opt("Threads", str(opp_sf_threads))
    set_opp_sf_opt("Hash", str(opp_sf_hash))
    opp_file_effective = resolve_home_path(str(args.opp_file)) if getattr(args, "opp_file", None) else None
    if opp_file_effective:
        set_opp_sf_opt("EvalFile", opp_file_effective)
    if opp_syzygy_dir_effective:
        set_opp_sf_opt("SyzygyPath", opp_syzygy_dir_effective)
    for spec in args.opp_sf_option:
        try:
            k, v = _parse_opp_sf_option(spec)
        except ValueError as e:
            raise SystemExit(str(e))
        set_opp_sf_opt(k, v)
    # Reflect any overrides of Threads/Hash back into metadata.
    for k, v in opp_sf_opts.items():
        if k.lower() == "threads":
            opp_sf_threads = _as_int(v, opp_sf_threads)
        elif k.lower() == "hash":
            opp_sf_hash = _as_int(v, opp_sf_hash)

    def opp_sf_option_args() -> list[str]:
        return [f"option.{k}={v}" for k, v in opp_sf_opts.items()]

    maxxen_exe = Path(args.maxxen_exe)
    sf_exe = Path(args.sf_exe)
    # Internal Stockfish binary resolution:
    #  1) --internal-sf-exe CLI flag (e.g. Stockfish dev) wins;
    #  2) otherwise an explicit engines.stockfish.path in a --merge-config
    #     overlay is honored (not clobbered by --sf-exe);
    #  3) otherwise historical default --sf-exe.
    # --sf-exe always remains the opponent Stockfish binary.
    merge_profile_sf_path: str | None = None
    for mc in merge_configs:
        try:
            mkv = parse_toml_kv(mc.read_text(encoding="utf-8"))
        except Exception:
            mkv = {}
        raw_p = mkv.get(("engines.stockfish", "path"))
        if raw_p:
            raw_p = raw_p.strip()
            if raw_p.startswith('"'):
                try:
                    merge_profile_sf_path = resolve_home_path(json.loads(raw_p))
                except Exception:
                    pass
            else:
                merge_profile_sf_path = resolve_home_path(raw_p)
    if getattr(args, "internal_sf_exe", None):
        internal_sf_exe = Path(resolve_home_path(str(args.internal_sf_exe)))
    elif merge_profile_sf_path:
        internal_sf_exe = Path(merge_profile_sf_path)
    else:
        internal_sf_exe = sf_exe
    sf_eval_file_effective: str | None = None
    if getattr(args, "sf_eval_file", None):
        sf_eval_file_effective = resolve_home_path(str(args.sf_eval_file))
    lc0_exe = Path(args.lc0_exe)
    internal_lc0_exe = Path(args.internal_lc0_exe) if args.internal_lc0_exe else lc0_exe
    opp_lc0_exe = Path(args.opp_lc0_exe) if args.opp_lc0_exe else lc0_exe

    # Internal Triumviratus binary resolution:
    #  1) --internal-tri-exe CLI flag wins;
    #  2) otherwise engines.triumviratus.path from merged/base config;
    #  3) otherwise default TRI_EXE.
    merge_profile_tri_path: str | None = None
    for mc in merge_configs:
        try:
            mkv = parse_toml_kv(mc.read_text(encoding="utf-8"))
        except Exception:
            mkv = {}
        raw_p = mkv.get(("engines.triumviratus", "path"))
        if raw_p:
            raw_p = raw_p.strip()
            try:
                merge_profile_tri_path = resolve_home_path(json.loads(raw_p)) if raw_p.startswith('"') else resolve_home_path(raw_p)
            except Exception:
                pass
    raw_base_tri = cfg_val("engines.triumviratus", "path")
    base_tri_path: str | None = None
    if raw_base_tri:
        raw_base_tri = raw_base_tri.strip()
        try:
            base_tri_path = resolve_home_path(json.loads(raw_base_tri)) if raw_base_tri.startswith('"') else resolve_home_path(raw_base_tri)
        except Exception:
            base_tri_path = None
    if getattr(args, "internal_tri_exe", None):
        internal_tri_exe = Path(resolve_home_path(str(args.internal_tri_exe)))
    elif merge_profile_tri_path:
        internal_tri_exe = Path(merge_profile_tri_path)
    elif base_tri_path:
        internal_tri_exe = Path(base_tri_path)
    else:
        internal_tri_exe = TRI_EXE

    # Opponent identity resolution (preserves historical defaults for existing matchups).
    opp_exe_arg = getattr(args, "opp_exe", None)
    opp_name_arg = getattr(args, "opp_name", None)
    if args.matchup == "maxxen_vs_tri":
        opponent_kind = "triumviratus"
        opp_exe = Path(resolve_home_path(str(opp_exe_arg))) if opp_exe_arg else TRI_EXE
        opp_display = opp_name_arg or "Triumviratus9"
    elif args.matchup == "maxxen_vs_opp":
        opponent_kind = "generic"
        opp_exe = Path(resolve_home_path(str(opp_exe_arg))) if opp_exe_arg else sf_exe
        opp_display = opp_name_arg or opp_exe.stem
    elif args.matchup in ("maxxen_vs_sf", "sf_baseline"):
        opponent_kind = "stockfish19"
        opp_exe = Path(resolve_home_path(str(opp_exe_arg))) if opp_exe_arg else sf_exe
        opp_display = opp_name_arg or "Stockfish19"
    elif args.matchup in ("maxxen_vs_lc0", "sf_vs_lc0"):
        opponent_kind = "lc0"
        opp_exe = opp_lc0_exe
        opp_display = opp_name_arg or "Lc0CUDA"
    else:
        opponent_kind = "stockfish19"
        opp_exe = sf_exe
        opp_display = opp_name_arg or "Stockfish19"

    # Build shared kwargs for make_config.
    def mk_kwargs(stage_rel: str, **extra) -> dict:
        kw = dict(
            base_config=base_config,
            merge_configs=merge_configs,
            fusion_mode=fusion_mode,
            lc0_enabled=lc0_enabled_cli,
            ranker_enabled=ranker_enabled,
            ranker_weight=ranker_weight,
            ranker_threshold=ranker_threshold,
            ranker_model=ranker_model,
            sf_threads=sf_threads,
            sf_hash=sf_hash,
            sf_multipv=sf_multipv,
            sf_path=str(internal_sf_exe),
            sf_eval_file=sf_eval_file_effective,
            tri_enabled=tri_enabled,
            tri_threads=tri_threads,
            tri_hash=tri_hash,
            tri_multipv=tri_multipv,
            tri_path=str(internal_tri_exe) if getattr(args, "internal_tri_exe", None) else None,
            tri_eval_file=tri_eval_file_effective,
            tri_move_overhead_ms=tri_move_overhead_ms,
            lc0_path=str(internal_lc0_exe),
            lc0_args=cfg_lc0_args,
            lc0_weights=effective_lc0_weights,
            lc0_threads=lc0_cfg_threads,
            lc0_multipv=lc0_multipv,
            lc0_minibatch=lc0_cfg_minibatch,
            lc0_move_overhead_ms=lc0_cfg_move_overhead_ms,
            lc0_syzygy_dir=lc0_syzygy_dir,
            syzygy_dir=syzygy_dir,
            log_all=args.log_all,
        )
        kw.update(extra)
        return kw

    cmd = [args.cutechess]
    tmp_cfgs: list[Path] = []
    maxxen_budget_args: list[str] = []
    if getattr(args, "thread_budget", None) is not None:
        if args.thread_budget <= 0:
            raise SystemExit("--thread-budget must be > 0")
        maxxen_budget_args = ["arg=--thread-budget", f"arg={args.thread_budget}"]

    def maxxen_config_args(cfg_path: Path) -> list[str]:
        return ["arg=--config", f"arg={cfg_path}", *maxxen_budget_args]

    def auto_profile_meta(eff_summaries: dict) -> dict:
        primary = next(iter(eff_summaries.values()), {}) if eff_summaries else {}
        eng = primary.get("engine", {})
        cli_b = getattr(args, "thread_budget", None)
        if eng.get("auto_thread_profile") != "true":
            return {
                "auto_thread_profile": False,
                "thread_budget": cli_b,
                "thread_budget_resolved": cli_b if cli_b is not None else None,
                "auto_branch_expected": None,
                "auto_runtime_summary_expected": None,
            }
        env_raw = os.environ.get("MAXXEN_THREAD_BUDGET", "")
        env_b = _as_int(env_raw.strip(), 0) if str(env_raw).strip() else 0
        hw = os.cpu_count() or 1
        budget = cli_b if (cli_b is not None and cli_b > 0) else (env_b if env_b > 0 else hw)
        budget = max(1, budget)
        min_8t = max(1, _as_int(eng.get("auto_8t_min_threads"), 8))
        sf_4t = max(1, _as_int(eng.get("auto_sf_4t_threads"), 4))
        sf_8t = max(1, _as_int(eng.get("auto_sf_8t_threads"), 8))
        mpv = max(1, _as_int(eng.get("auto_sf_multipv"), 1))
        if budget >= min_8t:
            sf_threads = sf_8t
        else:
            sf_threads = min(sf_4t, budget)
        expected = (
            f"auto_thread_profile budget={budget} branch=sf_only "
            f"sf_threads={sf_threads} mpv={mpv} tri=off mode=hybrid"
        )
        return {
            "auto_thread_profile": True,
            "thread_budget": cli_b,
            "thread_budget_resolved": budget,
            "auto_branch_expected": "sf_only",
            "auto_runtime_summary_expected": expected,
        }

    if args.matchup == "maxxen_vs_sf":
        cfg_a = out_dir / "maxxen_a.toml"
        make_config(cfg_a, f"bench/results/{args.name}/stage_a", **mk_kwargs(f"bench/results/{args.name}/stage_a"))
        tmp_cfgs.append(cfg_a)
        cmd += [
            "-engine", f"cmd={maxxen_exe}", f"dir={maxxen_exe.parent}", "name=Maxxen",
            f"stderr={out_dir / 'maxxen_stderr.log'}",
            *maxxen_config_args(cfg_a),
            "-engine", f"cmd={opp_exe}", f"dir={opp_exe.parent}", f"name={opp_display}",
            f"stderr={out_dir / 'sf_stderr.log'}",
            *opp_sf_option_args(),
        ]
    elif args.matchup in ("maxxen_vs_tri", "maxxen_vs_opp"):
        cfg_a = out_dir / "maxxen_a.toml"
        make_config(cfg_a, f"bench/results/{args.name}/stage_a", **mk_kwargs(f"bench/results/{args.name}/stage_a"))
        tmp_cfgs.append(cfg_a)
        opp_stderr_name = "tri_stderr.log" if args.matchup == "maxxen_vs_tri" else "opp_stderr.log"
        cmd += [
            "-engine", f"cmd={maxxen_exe}", f"dir={maxxen_exe.parent}", "name=Maxxen",
            f"stderr={out_dir / 'maxxen_stderr.log'}",
            *maxxen_config_args(cfg_a),
            "-engine", f"cmd={opp_exe}", f"dir={opp_exe.parent}", f"name={opp_display}",
            f"stderr={out_dir / opp_stderr_name}",
            *opp_sf_option_args(),
        ]
    elif args.matchup == "maxxen_vs_lc0":
        cfg_a = out_dir / "maxxen_a.toml"
        make_config(cfg_a, f"bench/results/{args.name}/stage_a", **mk_kwargs(f"bench/results/{args.name}/stage_a"))
        tmp_cfgs.append(cfg_a)
        eng_b = [
            "-engine", f"cmd={opp_lc0_exe}", f"dir={opp_lc0_exe.parent}", "name=Lc0CUDA",
            f"stderr={out_dir / 'lc0_stderr.log'}",
        ]
        for a in lc0_args:
            eng_b.append(f"arg={a}")
        eng_b += [
            f"option.Threads={opp_lc0_threads}",
            f"option.MinibatchSize={opp_lc0_minibatch}",
        ]
        if opp_syzygy_dir_effective:
            eng_b.append(f"option.SyzygyPath={opp_syzygy_dir_effective}")
        if opp_lc0_option_multipv > 0:
            eng_b.append(f"option.MultiPV={opp_lc0_option_multipv}")
        for k, v in opp_lc0_opts.items():
            eng_b.append(f"option.{k}={v}")
        cmd += [
            "-engine", f"cmd={maxxen_exe}", f"dir={maxxen_exe.parent}", "name=Maxxen",
            f"stderr={out_dir / 'maxxen_stderr.log'}",
            *maxxen_config_args(cfg_a),
            *eng_b,
        ]
    elif args.matchup == "ablation_ranker":
        cfg_a = out_dir / "maxxen_ranker.toml"
        cfg_b = out_dir / "maxxen_noranker.toml"
        make_config(cfg_a, f"bench/results/{args.name}/stage_a", **mk_kwargs(f"bench/results/{args.name}/stage_a", ranker_enabled=True))
        make_config(cfg_b, f"bench/results/{args.name}/stage_b", **mk_kwargs(f"bench/results/{args.name}/stage_b", ranker_enabled=False))
        tmp_cfgs += [cfg_a, cfg_b]
        cmd += [
            "-engine", f"cmd={maxxen_exe}", f"dir={maxxen_exe.parent}", "name=MaxxenRanker",
            f"stderr={out_dir / 'maxxen_ranker_stderr.log'}",
            *maxxen_config_args(cfg_a),
            "-engine", f"cmd={maxxen_exe}", f"dir={maxxen_exe.parent}", "name=MaxxenNoRanker",
            f"stderr={out_dir / 'maxxen_noranker_stderr.log'}",
            *maxxen_config_args(cfg_b),
        ]
    elif args.matchup == "sf_vs_lc0":
        cmd += [
            "-engine", f"cmd={sf_exe}", f"dir={sf_exe.parent}", "name=Stockfish19",
            f"stderr={out_dir / 'sf_stderr.log'}",
            *opp_sf_option_args(),
            "-engine", f"cmd={opp_lc0_exe}", f"dir={opp_lc0_exe.parent}", "name=Lc0CUDA",
            f"stderr={out_dir / 'lc0_stderr.log'}",
        ]
        for a in lc0_args:
            cmd.append(f"arg={a}")
        cmd += [
            f"option.Threads={opp_lc0_threads}",
            f"option.MinibatchSize={opp_lc0_minibatch}",
        ]
        if opp_syzygy_dir_effective:
            cmd.append(f"option.SyzygyPath={opp_syzygy_dir_effective}")
        if opp_lc0_option_multipv > 0:
            cmd.append(f"option.MultiPV={opp_lc0_option_multipv}")
        for k, v in opp_lc0_opts.items():
            cmd.append(f"option.{k}={v}")
    else:
        cfg_a = out_dir / "maxxen_sf.toml"
        make_config(cfg_a, f"bench/results/{args.name}/stage_a", **mk_kwargs(f"bench/results/{args.name}/stage_a", fusion_mode="stockfish_only", lc0_enabled=False))
        tmp_cfgs.append(cfg_a)
        cmd += [
            "-engine", f"cmd={maxxen_exe}", f"dir={maxxen_exe.parent}", "name=MaxxenSF",
            f"stderr={out_dir / 'maxxen_sf_stderr.log'}",
            *maxxen_config_args(cfg_a),
            "-engine", f"cmd={sf_exe}", f"dir={sf_exe.parent}", "name=Stockfish19",
            f"stderr={out_dir / 'sf_stderr.log'}",
            *opp_sf_option_args(),
        ]

    # Optional same-slice paired opening selection: deterministic shuffle and
    # slice so every profile job in a matchup uses identical openings/colors.
    effective_book = Path(args.book)
    book_slice_meta: dict | None = None
    if args.openings_seed is not None or args.openings_slice_start > 0 or args.openings_slice_count > 0:
        if not effective_book.is_file():
            raise SystemExit(f"book not found: {effective_book}")
        raw_lines = [ln.strip() for ln in effective_book.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
        order = list(range(len(raw_lines)))
        if args.openings_seed is not None:
            random.Random(args.openings_seed).shuffle(order)
        ordered_lines = [raw_lines[i] for i in order]
        slice_count = args.openings_slice_count if args.openings_slice_count > 0 else max(1, (args.games + 1) // 2)
        slice_start = max(0, args.openings_slice_start)
        if slice_start + slice_count > len(ordered_lines):
            raise SystemExit(
                f"book slice out of range: start={slice_start} count={slice_count} lines={len(ordered_lines)}"
            )
        slice_lines = ordered_lines[slice_start:slice_start + slice_count]
        slice_path = out_dir / "book_slice.epd"
        slice_path.write_text("\n".join(slice_lines) + "\n", encoding="utf-8")
        effective_book = slice_path
        book_slice_meta = {
            "source_book": str(args.book),
            "source_sha256": hashlib.sha256(Path(args.book).read_bytes()).hexdigest(),
            "shuffle_seed": args.openings_seed,
            "slice_start": slice_start,
            "slice_count": slice_count,
            "slice_indices": order[slice_start:slice_start + slice_count],
            "slice_sha256": hashlib.sha256(slice_path.read_bytes()).hexdigest(),
            "slice_file": str(slice_path),
            "slice_fens": [ln.split(";")[0].strip() if ";" in ln else ln.strip() for ln in slice_lines],
        }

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
        "-openings", f"file={effective_book}", "format=epd", "order=sequential",
        "-sprt", f"elo0={args.elo0}", f"elo1={args.elo1}", f"alpha={args.alpha}", f"beta={args.beta}",
        "-pgnout", str(pgn),
    ]
    if args.debug:
        cmd += ["-debug", "all"]

    if args.dry_run:
        eff_cfg_summaries = {c.name: effective_config_summary(c) for c in tmp_cfgs}
        dry_sf_eval = sf_eval_file_effective
        if dry_sf_eval is None and eff_cfg_summaries:
            raw_ev = next(iter(eff_cfg_summaries.values())).get("engines.stockfish", {}).get("eval_file")
            if raw_ev and raw_ev != '""':
                try:
                    dry_sf_eval = json.loads(raw_ev) if raw_ev.startswith('"') else raw_ev
                except Exception:
                    dry_sf_eval = raw_ev
        print(json.dumps({
            "name": args.name,
            "matchup": args.matchup,
            "dry_run": True,
            "tc": f"st={args.st}" if args.st > 0 else args.tc,
            "cmd": cmd,
            "configs": [str(c) for c in tmp_cfgs],
            "internal_sf_exe": str(internal_sf_exe),
            "internal_sf_eval_file": dry_sf_eval,
            "internal_tri_exe": str(internal_tri_exe),
            "internal_tri_eval_file": tri_eval_file_effective,
            "opponent_kind": opponent_kind,
            "opponent_sf_exe": str(opp_exe) if opponent_kind == "stockfish19" else "",
            "opponent_exe": str(opp_exe),
            "opponent_name": opp_display,
            "opponent_file": opp_file_effective,
            "opp_sf_options": opp_sf_opts,
            "internal_lc0_backend": effective_lc0_backend if not args.lc0_args_csv else next((a.split("=", 1)[1] for a in lc0_args if a.startswith("--backend=")), None),
            "internal_lc0_backend_opts": effective_lc0_backend_opts,
            "internal_lc0_weights": effective_lc0_weights,
            "lc0_args": lc0_args,
            "book": str(args.book),
            "book_used": str(effective_book),
            "book_slice": book_slice_meta,
            **auto_profile_meta(eff_cfg_summaries),
            "effective_configs": eff_cfg_summaries,
        }, indent=2), flush=True)
        return 0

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
        if args.matchup == "sf_vs_lc0":
            return name.startswith("Stockfish")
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
    eng_a_label = (
        "Maxxen" if args.matchup in ("maxxen_vs_sf", "maxxen_vs_lc0", "maxxen_vs_tri", "maxxen_vs_opp")
        else ("MaxxenRanker" if args.matchup == "ablation_ranker"
              else ("MaxxenSF" if args.matchup == "sf_baseline" else "Stockfish19"))
    )
    eff_cfg_summaries = {c.name: effective_config_summary(c) for c in tmp_cfgs}

    def sha256_file_hex(p) -> str | None:
        try:
            pp = Path(p)
            if not pp.is_file():
                return None
            h = hashlib.sha256()
            with pp.open("rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
            return h.hexdigest()
        except Exception:
            return None

    internal_sf_sha = sha256_file_hex(internal_sf_exe)
    internal_tri_sha = sha256_file_hex(internal_tri_exe)
    opp_exe_sha = sha256_file_hex(opp_exe)
    eff_sf_eval = sf_eval_file_effective
    if eff_sf_eval is None and eff_cfg_summaries:
        raw_ev = next(iter(eff_cfg_summaries.values())).get("engines.stockfish", {}).get("eval_file")
        if raw_ev and raw_ev != '""':
            try:
                eff_sf_eval = json.loads(raw_ev) if raw_ev.startswith('"') else raw_ev
            except Exception:
                eff_sf_eval = raw_ev
    if eff_cfg_summaries:
        primary_sum = next(iter(eff_cfg_summaries.values()))
        eff_sf_thr = _as_int(primary_sum.get("engines.stockfish", {}).get("threads") or str(sf_threads), sf_threads)
        eff_sf_hash = _as_int(primary_sum.get("engines.stockfish", {}).get("hash_mb") or str(sf_hash), sf_hash)
        eff_sf_mpv = _as_int(primary_sum.get("engines.stockfish", {}).get("multipv"), 0) or sf_multipv
        eff_tri_thr = _as_int(primary_sum.get("engines.triumviratus", {}).get("threads") or (str(tri_threads) if tri_threads is not None else ""), 0) or tri_threads
        eff_tri_hash = _as_int(primary_sum.get("engines.triumviratus", {}).get("hash_mb") or (str(tri_hash) if tri_hash is not None else ""), 0) or tri_hash
        eff_tri_mpv = _as_int(primary_sum.get("engines.triumviratus", {}).get("multipv") or (str(tri_multipv) if tri_multipv is not None else ""), 0) or tri_multipv
        eff_tri_eval = tri_eval_file_effective
        raw_tri_ev = primary_sum.get("engines.triumviratus", {}).get("eval_file")
        if eff_tri_eval is None and raw_tri_ev and raw_tri_ev != '""':
            try:
                eff_tri_eval = json.loads(raw_tri_ev) if raw_tri_ev.startswith('"') else raw_tri_ev
            except Exception:
                eff_tri_eval = raw_tri_ev
        eff_lc0_thr = _as_int(primary_sum.get("engines.lc0", {}).get("threads"), 0) or lc0_cfg_threads
        eff_lc0_mpv = _as_int(primary_sum.get("engines.lc0", {}).get("multipv"), 0) or lc0_multipv
        eff_lc0_mb = _as_int(primary_sum.get("engines.lc0", {}).get("minibatch_size"), 0) or lc0_cfg_minibatch
        raw_lc0_mo = primary_sum.get("engines.lc0", {}).get("move_overhead_ms")
        eff_lc0_move_overhead = int(raw_lc0_mo) if raw_lc0_mo is not None and str(raw_lc0_mo).lstrip("-").isdigit() else None
        eff_lc0_syz = primary_sum.get("engines.lc0", {}).get("syzygy_dir")
        if eff_lc0_syz is not None and eff_lc0_syz.startswith('"'):
            try:
                eff_lc0_syz = json.loads(eff_lc0_syz)
            except Exception:
                pass
    else:
        eff_sf_thr = eff_sf_hash = eff_sf_mpv = None
        eff_tri_thr = eff_tri_hash = eff_tri_mpv = None
        eff_tri_eval = tri_eval_file_effective
        eff_lc0_thr = eff_lc0_mpv = eff_lc0_mb = None
        eff_lc0_move_overhead = None
        eff_lc0_syz = None
    report = {
        "name": args.name,
        "matchup": args.matchup,
        "elapsed_sec": elapsed,
        "returncode": proc.returncode,
        "tc": tc_label,
        "games_requested": args.games,
        "pgn_games": len(results),
        "engine_a": eng_a_label,
        "engine_a_raw_scores": {"wins": eng_a_w, "draws": draws, "losses": eng_b_w, "incomplete": incomplete},
        "white_perspective": {"1-0": w, "draws": d, "0-1": l},
        "sprt_stats": stats,
        "cutechess_sprt_lines": sprt_lines[-8:],
        "cmd": cmd,
        "pgn": str(pgn),
        "configs": [str(c) for c in tmp_cfgs],
        "book": str(args.book),
        "book_used": str(effective_book),
        "book_slice": book_slice_meta,
        "fair_match_meta": {
            "base_config": str(base_config),
            "merge_configs": [str(mc) for mc in merge_configs],
            "internal_sf_threads": eff_sf_thr,
            "internal_sf_hash_mb": eff_sf_hash,
            "internal_sf_multipv": eff_sf_mpv,
            "internal_sf_exe": str(internal_sf_exe),
            "internal_sf_exe_sha256": internal_sf_sha,
            "internal_sf_eval_file": eff_sf_eval,
            "internal_tri_exe": str(internal_tri_exe),
            "internal_tri_exe_sha256": internal_tri_sha,
            "internal_tri_threads": eff_tri_thr,
            "internal_tri_hash_mb": eff_tri_hash,
            "internal_tri_multipv": eff_tri_mpv,
            "internal_tri_eval_file": eff_tri_eval,
            "opponent_kind": opponent_kind,
            "opponent_sf_exe": str(opp_exe) if opponent_kind == "stockfish19" else "",
            "opponent_exe": str(opp_exe),
            "opponent_exe_sha256": opp_exe_sha,
            "opponent_name": opp_display,
            "opponent_file": opp_file_effective,
            "internal_lc0_threads": eff_lc0_thr,
            "internal_lc0_multipv": eff_lc0_mpv,
            "internal_lc0_minibatch": eff_lc0_mb,
            "internal_lc0_move_overhead_ms": eff_lc0_move_overhead,
            "internal_lc0_syzygy_dir": eff_lc0_syz,
            "internal_lc0_args": lc0_args,
            "internal_lc0_backend": effective_lc0_backend if not args.lc0_args_csv else next((a.split("=", 1)[1] for a in lc0_args if a.startswith("--backend=")), None),
            "internal_lc0_backend_opts": effective_lc0_backend_opts,
            "internal_lc0_weights": effective_lc0_weights,
            "internal_lc0_exe": str(internal_lc0_exe),
            "opp_lc0_exe": str(opp_lc0_exe),
            "opp_sf_threads": opp_sf_threads,
            "opp_sf_hash_mb": opp_sf_hash,
            "opp_sf_options": opp_sf_opts,
            "opp_syzygy_dir": opp_syzygy_dir_effective,
            "opp_lc0_threads": opp_lc0_threads,
            "opp_lc0_minibatch": opp_lc0_minibatch,
            "opp_lc0_multipv": opp_lc0_option_multipv,
            "opp_lc0_options": opp_lc0_opts,
            **auto_profile_meta(eff_cfg_summaries),
            "effective_configs": eff_cfg_summaries,
        },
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
