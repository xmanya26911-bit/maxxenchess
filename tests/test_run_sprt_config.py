#!/usr/bin/env python3
"""Unit/dry-run tests for run_sprt.py multiplexing / Lc0 config / opponent Lc0 options."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import run_sprt as rs  # noqa: E402


def check(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def dry_run(args: list[str], env_extra: dict[str, str] | None = None) -> dict:
    env = None
    if env_extra:
        env = os.environ.copy()
        env.update(env_extra)
    cmd = [sys.executable, str(ROOT / "scripts" / "run_sprt.py"), *args, "--dry-run"]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=60, cwd=str(ROOT), env=env)
    if r.returncode != 0:
        raise AssertionError(f"dry-run failed rc={r.returncode}: {r.stderr[-800:]}\n{r.stdout[-400:]}")
    data = json.loads(r.stdout)
    check(data.get("dry_run") is True, "dry_run flag missing")
    return data


def read_section_key(cfg_path: Path, section: str, key: str) -> str | None:
    txt = cfg_path.read_text(encoding="utf-8")
    return rs.read_toml_literal(txt, section, key)


def main() -> int:
    # 1) set_section_key inserts a missing key into the target section, not EOF.
    base = '[engines.lc0]\nthreads = 2\n\n[fusion]\nmode = "hybrid"\n'
    out = rs.set_section_key(base, "engines.lc0", "move_overhead_ms", "30")
    kv = rs.parse_toml_kv(out)
    check(kv[("engines.lc0", "move_overhead_ms")] == "30", "move_overhead_ms inserted")
    check(kv[("fusion", "mode")] == '"hybrid"', "fusion section preserved")
    lines = out.splitlines()
    idx_lc0 = lines.index("[engines.lc0]")
    idx_move = next(i for i, l in enumerate(lines) if l.startswith("move_overhead_ms"))
    idx_fusion = lines.index("[fusion]")
    check(idx_lc0 < idx_move < idx_fusion, "move_overhead_ms placed before [fusion]")

    # 2) Overlay merge + summary keys for engines.lc0.move_overhead_ms / syzygy_dir.
    overlay = (
        '[engines.lc0]\n'
        'args = ["--backend=multiplexing", "--backend-opts=a(backend=cuda-fp16, gpu=0), b(backend=cuda-fp16, gpu=1)"]\n'
        'move_overhead_ms = 30\n'
        'syzygy_dir = "bench/syzygy"\n'
    )
    merged = rs.merge_toml_text(base, [overlay])
    kv2 = rs.parse_toml_kv(merged)
    check(kv2[("engines.lc0", "move_overhead_ms")] == "30", "merge move_overhead_ms")
    check(kv2[("engines.lc0", "syzygy_dir")] == '"bench/syzygy"', "merge lc0 syzygy_dir")
    check(kv2[("engines.lc0", "threads")] == "2", "merge preserves threads")

    tmpdir = Path(tempfile.mkdtemp(prefix="maxxen_sprt_cfg_test_"))
    created: list[Path] = []
    try:
        prof = tmpdir / "mux_profile.toml"
        prof.write_text(overlay, encoding="utf-8")
        mux_opts = "a(backend=cuda-fp16, gpu=0), b(backend=cuda-fp16, gpu=1)"

        # 3) make_config direct: integration of merge profile + explicit CLI options.
        cfg = tmpdir / "direct.toml"
        rs.make_config(
            cfg,
            "stage/opt/stage_test_direct",
            base_config=ROOT / "config" / "maxxen_gpu.toml",
            merge_configs=[prof],
            sf_path=str(rs.SF_EXE),
            lc0_path=str(rs.LC0_EXE),
            lc0_args=["--backend=multiplexing", f"--backend-opts={mux_opts}", "--weights=engines/lc0/BT4.pb.gz"],
            lc0_move_overhead_ms=30,
            lc0_syzygy_dir="bench/syzygy",
        )
        summ = rs.effective_config_summary(cfg)
        check("multiplexing" in summ["engines.lc0"]["args"], "direct args multiplexing")
        check(mux_opts in summ["engines.lc0"]["args"], "direct args backend-opts preserved")
        check(summ["engines.lc0"]["move_overhead_ms"] == "30", "direct move_overhead_ms 30")
        check(summ["engines.lc0"]["syzygy_dir"] == '"bench/syzygy"', "direct lc0 syzygy_dir")
        check(summ["fusion"]["syzygy_dir"] == '"bench/syzygy"', "fusion syzygy unchanged")

        # 4A) Linux-sprt v7 mux flow: profile+overlay merge-config, NO --lc0-backend/--lc0-weights.
        name_a = "_test_v7_mux_a"
        created.append(ROOT / "bench" / "results" / name_a)
        da = dry_run([
            "--name", name_a, "--matchup", "maxxen_vs_sf", "--games", "8",
            "--concurrency", "1", "--st", "1.0", "--timemargin", "20000",
            "--book", str(rs.UHO200_BOOK),
            "--base-config", str(ROOT / "config" / "maxxen_gpu.toml"),
            "--merge-config", str(prof),
            "--syzygy-dir", "",
            "--elo0", "0.0", "--elo1", "10.0", "--alpha", "0.05", "--beta", "0.05",
            "--log-all", "--debug",
        ])
        check(da["internal_lc0_backend"] == "multiplexing", f"dryrun A backend: {da['internal_lc0_backend']}")
        check(da["internal_lc0_backend_opts"] == mux_opts, f"dryrun A opts: {da['internal_lc0_backend_opts']}")
        check(any(a.startswith("--weights=") and a.endswith(".pb.gz") for a in da["lc0_args"]),
              f"dryrun A weights: {da['lc0_args']}")
        cfg_a = Path(da["configs"][0])
        eff_a = da["effective_configs"]["maxxen_a.toml"]
        check(eff_a["engines.lc0"]["move_overhead_ms"] == "30", "dryrun A move_overhead_ms=30")
        check("--backend-opts=" in eff_a["engines.lc0"]["args"], "dryrun A backend-opts in config")
        check("--backend=multiplexing" in eff_a["engines.lc0"]["args"], "dryrun A backend in config")
        check(eff_a["fusion"]["syzygy_dir"] == '""', "dryrun A syzygy disabled")

        # 4A2) Kernel overlay after profile (anonymous subdicts + max_batch=256):
        #      overrides args only, keeps move_overhead_ms=30 from v7 profile.
        kernel_overlay = tmpdir / "kernel_overlay.toml"
        kernel_opts = "a(backend=cuda-fp16,gpu=0,max_batch=256),b(backend=cuda-fp16,gpu=1,max_batch=256)"
        kernel_overlay.write_text(
            '[engines.lc0]\nargs = ' + json.dumps(["--backend=multiplexing", f"--backend-opts={kernel_opts}"]) + "\n",
            encoding="utf-8",
        )
        name_a2 = "_test_v7_mux_a2"
        created.append(ROOT / "bench" / "results" / name_a2)
        da2 = dry_run([
            "--name", name_a2, "--matchup", "maxxen_vs_sf", "--games", "8",
            "--concurrency", "1", "--st", "1.0", "--timemargin", "20000",
            "--book", str(rs.UHO200_BOOK),
            "--base-config", str(ROOT / "config" / "maxxen_gpu.toml"),
            "--merge-config", str(ROOT / "stage" / "opt" / "profiles" / "v7_p00_mux_baseline.toml"),
            "--merge-config", str(kernel_overlay),
            "--syzygy-dir", "",
        ])
        eff_a2 = da2["effective_configs"]["maxxen_a.toml"]
        check(da2["internal_lc0_backend"] == "multiplexing", "dryrun A2 backend")
        check(da2["internal_lc0_backend_opts"] == kernel_opts, f"dryrun A2 opts: {da2['internal_lc0_backend_opts']}")
        check(eff_a2["engines.lc0"]["move_overhead_ms"] == "30", "dryrun A2 profile move_overhead_ms=30 preserved")

        # 4B) CLI --lc0-arg (space-separated value form normalized) + backend-opts + overhead + lc0 syzygy.
        name_b = "_test_v7_mux_b"
        created.append(ROOT / "bench" / "results" / name_b)
        db = dry_run([
            "--name", name_b, "--matchup", "maxxen_vs_sf", "--games", "2", "--st", "1.0",
            "--book", str(rs.UHO200_BOOK),
            "--base-config", str(ROOT / "config" / "maxxen_gpu.toml"),
            "--lc0-arg", "--backend=multiplexing",
            "--lc0-arg=--backend-opts=a(backend=cuda-fp16,gpu=0),b(backend=cuda-fp16,gpu=1)",
            "--lc0-cfg-move-overhead-ms", "30",
            "--lc0-syzygy-dir", "bench/syzygy",
        ])
        eff_b = db["effective_configs"]["maxxen_a.toml"]
        check(db["internal_lc0_backend"] == "multiplexing", "dryrun B backend")
        check(db["internal_lc0_backend_opts"] == "a(backend=cuda-fp16,gpu=0),b(backend=cuda-fp16,gpu=1)",
              f"dryrun B opts: {db['internal_lc0_backend_opts']}")
        check(eff_b["engines.lc0"]["move_overhead_ms"] == "30", "dryrun B move_overhead_ms")
        check(eff_b["engines.lc0"]["syzygy_dir"] == '"bench/syzygy"', "dryrun B lc0 syzygy_dir")

        # 4C) Explicit --lc0-weights must not clobber profile --backend-opts.
        name_c = "_test_v7_mux_c"
        created.append(ROOT / "bench" / "results" / name_c)
        dc = dry_run([
            "--name", name_c, "--matchup", "maxxen_vs_sf", "--games", "2", "--st", "1.0",
            "--book", str(rs.UHO200_BOOK),
            "--base-config", str(ROOT / "config" / "maxxen_gpu.toml"),
            "--merge-config", str(prof),
            "--lc0-weights", str(ROOT / "engines" / "lc0" / "t1-256x10-distilled-swa-2432500.pb.gz"),
        ])
        check(dc["internal_lc0_backend"] == "multiplexing", "dryrun C backend")
        check(dc["internal_lc0_backend_opts"] == mux_opts, f"dryrun C opts clobbered: {dc['internal_lc0_backend_opts']}")
        check(any(a.endswith("t1-256x10-distilled-swa-2432500.pb.gz") for a in dc["lc0_args"]),
              f"dryrun C weights override: {dc['lc0_args']}")

        # 4D) Opponent Lc0 MoveOverheadMs=30 / generic options in maxxen_vs_lc0.
        name_d = "_test_v7_opp_lc0_opts"
        created.append(ROOT / "bench" / "results" / name_d)
        dd = dry_run([
            "--name", name_d, "--matchup", "maxxen_vs_lc0", "--games", "2", "--st", "1.0",
            "--book", str(rs.UHO200_BOOK),
            "--base-config", str(ROOT / "config" / "maxxen_gpu.toml"),
            "--opp-lc0-move-overhead-ms", "30",
            "--opp-lc0-option", "SmartPruningFactor=1.33",
        ])
        cmd_d = dd["cmd"]
        check("option.MoveOverheadMs=30" in cmd_d, f"opp MoveOverheadMs missing: {cmd_d}")
        check("option.SmartPruningFactor=1.33" in cmd_d, f"opp SmartPruningFactor missing: {cmd_d}")

        # 4E) Non-MPX baseline behavior unchanged (no new Lc0 overhead/syzygy keys injected).
        name_e = "_test_v7_nonmpx_baseline"
        created.append(ROOT / "bench" / "results" / name_e)
        de = dry_run([
            "--name", name_e, "--matchup", "maxxen_vs_sf", "--games", "2", "--st", "1.0",
            "--book", str(rs.UHO200_BOOK),
            "--base-config", str(ROOT / "config" / "maxxen.toml"),
            "--sf-threads", "2", "--sf-hash", "128",
        ])
        eff_e = de["effective_configs"]["maxxen_a.toml"]
        check("--backend=onnx-cpu" in eff_e["engines.lc0"]["args"], f"non-MPX backend: {eff_e['engines.lc0']['args']}")
        check("onnx-cpu" in de["lc0_args"][0], "non-MPX lc0_args backend")
        # Generated config should not gain engines.lc0.move_overhead_ms or engines.lc0.syzygy_dir.
        gen_e = Path(de["configs"][0]).read_text(encoding="utf-8")
        kv_e = rs.parse_toml_kv(gen_e)
        check(("engines.lc0", "move_overhead_ms") not in kv_e, "non-MPX must not inject lc0 move_overhead_ms")
        check(("engines.lc0", "syzygy_dir") not in kv_e, "non-MPX must not inject lc0 syzygy_dir")
        check(de.get("book_slice") is None, "no-slice dryrun book_slice should be None")

        # 4F) Same-slice paired protocol: identical seed/start/count gives identical
        #     opening slice across profiles/jobs; slice selection matches kernel shuffle.
        name_f = "_test_v7_slice_a"
        name_g = "_test_v7_slice_b"
        created += [ROOT / "bench" / "results" / name_f, ROOT / "bench" / "results" / name_g]
        df = dry_run([
            "--name", name_f, "--matchup", "maxxen_vs_sf", "--games", "8", "--st", "1.0",
            "--book", str(rs.UHO200_BOOK),
            "--openings-seed", "20261229", "--openings-slice-start", "0", "--openings-slice-count", "4",
            "--base-config", str(ROOT / "config" / "maxxen_gpu.toml"),
            "--merge-config", str(prof),
        ])
        dg = dry_run([
            "--name", name_g, "--matchup", "maxxen_vs_sf", "--games", "8", "--st", "1.0",
            "--book", str(rs.UHO200_BOOK),
            "--openings-seed", "20261229", "--openings-slice-start", "0", "--openings-slice-count", "4",
            "--base-config", str(ROOT / "config" / "maxxen_gpu.toml"),
            "--merge-config", str(ROOT / "stage" / "opt" / "profiles" / "v7_p20_mux_mpv1_compat_trust.toml"),
        ])
        bf, bg = df["book_slice"], dg["book_slice"]
        check(bf and bg, "book_slice meta present")
        check(bf["slice_sha256"] == bg["slice_sha256"], "same seed/start/count -> identical slice sha")
        check(bf["slice_indices"] == bg["slice_indices"] and len(bf["slice_indices"]) == 4, "slice indices paired")
        check(any("book_slice.epd" in str(x) for x in df["cmd"]), "dryrun cmd uses book_slice.epd")
        # Verify shuffle matches Kaggle kernel algorithm on uho_200.epd.
        raw = [ln.strip() for ln in rs.UHO200_BOOK.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
        idx = list(range(len(raw)))
        import random as _random
        _random.Random(20261229).shuffle(idx)
        check(bf["slice_indices"] == idx[:4], "slice indices match kernel Random(seed).shuffle")
        check(bf["slice_fens"] == [raw[i].split(";")[0].strip() if ";" in raw[i] else raw[i].strip() for i in idx[:4]],
              "slice FENs match")

        # Different start/count yields different slice (next 2 lines of same shuffled order).
        name_h = "_test_v7_slice_c"
        created.append(ROOT / "bench" / "results" / name_h)
        dh = dry_run([
            "--name", name_h, "--matchup", "maxxen_vs_sf", "--games", "4", "--st", "1.0",
            "--book", str(rs.UHO200_BOOK),
            "--openings-seed", "20261229", "--openings-slice-start", "4", "--openings-slice-count", "2",
            "--base-config", str(ROOT / "config" / "maxxen_gpu.toml"),
            "--merge-config", str(prof),
        ])
        bh = dh["book_slice"]
        check(bh["slice_indices"] == idx[4:6], "next slice indices")
        check(bh["slice_sha256"] != bf["slice_sha256"], "different slice sha")

        # 4G) SF-only profile/base: Lc0 disabled, hybrid fusion kept, internal Syzygy on,
        #     opponent Syzygy disabled ("" -> no option.SyzygyPath) or equal control (abs path).
        sf_base = ROOT / "config" / "maxxen_sf.toml"
        check(sf_base.is_file(), "config/maxxen_sf.toml exists")
        name_i = "_test_v11_sf_only_nosyz"
        created.append(ROOT / "bench" / "results" / name_i)
        di = dry_run([
            "--name", name_i, "--matchup", "maxxen_vs_sf", "--games", "8", "--st", "1.0",
            "--book", str(rs.UHO200_BOOK),
            "--base-config", str(sf_base),
            "--sf-threads", "4", "--sf-hash", "512", "--sf-multipv", "5",
            "--opp-sf-threads", "4", "--opp-sf-hash", "256",
            "--syzygy-dir", "bench/syzygy", "--opp-syzygy-dir", "",
            "--sf-exe", str(ROOT / "engines" / "stockfish-19" / "stockfish.exe"),
        ])
        eff_i = di["effective_configs"]["maxxen_a.toml"]
        check(eff_i["engines.lc0"]["enabled"] == "false", "SF-only lc0 disabled")
        check(eff_i["fusion"]["mode"] == '"hybrid"', "SF-only hybrid fusion mode")
        check(eff_i["fusion"]["syzygy_dir"] == '"bench/syzygy"', "SF-only internal syzygy on")
        check(eff_i["fusion"]["syzygy_pieces"] == "5", "SF-only syzygy pieces 5")
        check(eff_i["engines.stockfish"]["threads"] == "4", "SF-only sf threads 4")
        check(eff_i["engines.stockfish"]["hash_mb"] == "512", "SF-only sf hash 512")
        check(eff_i["engines.stockfish"]["multipv"] == "5", "SF-only sf mpv 5")
        check(eff_i["engines.stockfish"]["syzygy_probe_depth"] == "1", "SF syzygy probe depth 1")
        check(eff_i["engines.stockfish"]["syzygy_50move_rule"] == "1", "SF syzygy 50move on")
        check(eff_i["ranker"]["enabled"] == "true", "SF-only ranker enabled")
        check("option.Threads=4" in di["cmd"] and "option.Hash=256" in di["cmd"], "SF opp options")
        check(not any("SyzygyPath" in str(x) for x in di["cmd"]), "opp syzygy disabled when ''")

        # Equal-Syzygy control: --opp-syzygy-dir bench/syzygy resolved absolute path.
        name_j = "_test_v11_sf_only_eqsyzygy"
        created.append(ROOT / "bench" / "results" / name_j)
        dj = dry_run([
            "--name", name_j, "--matchup", "maxxen_vs_sf", "--games", "8", "--st", "1.0",
            "--book", str(rs.UHO200_BOOK),
            "--base-config", str(sf_base),
            "--opp-sf-threads", "4", "--opp-sf-hash", "512",
            "--syzygy-dir", "bench/syzygy", "--opp-syzygy-dir", "bench/syzygy",
            "--sf-exe", str(ROOT / "engines" / "stockfish-19" / "stockfish.exe"),
        ])
        exp_syz = rs.resolve_home_path("bench/syzygy")
        check(f"option.SyzygyPath={exp_syz}" in dj["cmd"], f"equal-syzygy abs path in cmd: {dj['cmd']}")
        eff_j = dj["effective_configs"]["maxxen_a.toml"]
        check(eff_j["fusion"]["syzygy_dir"] == '"bench/syzygy"', "equal syzygy internal")

        # --sf-only explicit flag on GPU base + v11 profile (with base syzygy override "").
        name_k = "_test_v11_sf_only_flag"
        created.append(ROOT / "bench" / "results" / name_k)
        dk = dry_run([
            "--name", name_k, "--matchup", "maxxen_vs_sf", "--games", "2", "--st", "1.0",
            "--book", str(rs.UHO200_BOOK),
            "--base-config", str(ROOT / "config" / "maxxen_gpu.toml"),
            "--merge-config", str(ROOT / "stage" / "opt" / "profiles" / "v11_sf_only_4t512_mpv5_ced_nosyzygy.toml"),
            "--sf-only", "--syzygy-dir", "",
        ])
        eff_k = dk["effective_configs"]["maxxen_a.toml"]
        check(eff_k["engines.lc0"]["enabled"] == "false", "--sf-only disables lc0")
        check(eff_k["fusion"]["mode"] == '"hybrid"', "--sf-only keeps hybrid fusion")
        check(eff_k["fusion"]["syzygy_dir"] == '""', "nosyzygy profile disables internal syzygy")
        check(eff_k["ranker"]["enabled"] == "true", "SF-only retention ranker enabled")
        # --no-ranker alias disables ranker on an SF-only base + ranker profile.
        name_l = "_test_v11_no_ranker_alias"
        created.append(ROOT / "bench" / "results" / name_l)
        dl = dry_run([
            "--name", name_l, "--matchup", "maxxen_vs_sf", "--games", "2", "--st", "1.0",
            "--book", str(rs.UHO200_BOOK),
            "--base-config", str(sf_base),
            "--merge-config", str(ROOT / "stage" / "opt" / "profiles" / "v11_sf_only_4t512_mpv3_mp1raw.toml"),
            "--no-ranker",
            "--syzygy-dir", "", "--opp-syzygy-dir", "",
        ])
        eff_l = dl["effective_configs"]["maxxen_a.toml"]
        check(eff_l["ranker"]["enabled"] == "false", "--no-ranker alias disables ranker")
        check(eff_l["engines.lc0"]["enabled"] == "false", "--no-ranker keeps SF-only lc0 disabled")

        # 4H) v12 SF dev support: --internal-sf-exe, --sf-eval-file, profile path
        #     override honored without clobbering opponent --sf-exe.
        dev_win = ROOT / "stage" / "sf_dev_20261229" / "win" / "stockfish" / "stockfish-windows-x86-64-universal.exe"
        dev_linux = ROOT / "stage" / "sf_dev_20261229" / "linux" / "stockfish" / "stockfish-linux-x86-64-universal"
        dev_nnue = ROOT / "stage" / "sf_dev_20261229" / "nn-36f9fbc7c134.nnue"
        check(dev_win.is_file() and dev_nnue.is_file(), "SF dev assets present locally")
        sf_opp = str(rs.SF_EXE)

        name_m = "_test_v12_sfdev_profile_path"
        created.append(ROOT / "bench" / "results" / name_m)
        dm = dry_run([
            "--name", name_m, "--matchup", "maxxen_vs_sf", "--games", "8", "--st", "1.0",
            "--book", str(rs.UHO200_BOOK),
            "--base-config", str(ROOT / "config" / "maxxen_sf.toml"),
            "--merge-config", str(ROOT / "stage" / "opt" / "profiles" / "v12_sfdev_eq4t512.toml"),
            "--opp-sf-threads", "4", "--opp-sf-hash", "512", "--opp-sf-option", "MultiPV=1",
            "--syzygy-dir", "", "--opp-syzygy-dir", "",
        ])
        eff_m = dm["effective_configs"]["maxxen_a.toml"]
        path_m = Path(json.loads(eff_m["engines.stockfish"]["path"]))
        check(path_m.resolve() == dev_win.resolve(), f"merge profile SF path honored: {path_m}")
        check(Path(dm["internal_sf_exe"]).resolve() == dev_win.resolve(), "dry_run internal_sf_exe = profile dev")
        check(any(str(rs.SF_EXE) in str(x) for x in dm["cmd"]), "opponent cmd remains --sf-exe SF19")
        check(eff_m["engines.lc0"]["enabled"] == "false" and eff_m["ranker"]["enabled"] == "false",
              "v12 pure dev profile lc0/ranker off")
        check(eff_m["fusion"]["syzygy_dir"] == '""', "v12 pure dev profile syzygy off")

        name_n = "_test_v12_internal_sf_override"
        created.append(ROOT / "bench" / "results" / name_n)
        dn = dry_run([
            "--name", name_n, "--matchup", "maxxen_vs_sf", "--games", "8", "--st", "1.0",
            "--book", str(rs.UHO200_BOOK),
            "--base-config", str(ROOT / "config" / "maxxen_sf.toml"),
            "--merge-config", str(ROOT / "stage" / "opt" / "profiles" / "v12_sfdev_eq4t512.toml"),
            "--internal-sf-exe", str(dev_linux),
            "--opp-sf-threads", "4", "--opp-sf-hash", "512",
        ])
        eff_n = dn["effective_configs"]["maxxen_a.toml"]
        path_n = Path(json.loads(eff_n["engines.stockfish"]["path"]))
        check(path_n.resolve() == dev_linux.resolve(), f"--internal-sf-exe overrides profile path: {path_n}")
        check(any(str(rs.SF_EXE) in str(x) for x in dn["cmd"]), "--internal-sf-exe leaves opponent SF19")
        check(not any(str(dev_linux) in str(x) for x in dn["cmd"]), "opponent cmd not dev internal exe")

        name_o = "_test_v12_sf_eval_file"
        created.append(ROOT / "bench" / "results" / name_o)
        do = dry_run([
            "--name", name_o, "--matchup", "maxxen_vs_sf", "--games", "8", "--st", "1.0",
            "--book", str(rs.UHO200_BOOK),
            "--base-config", str(ROOT / "config" / "maxxen_sf.toml"),
            "--merge-config", str(ROOT / "stage" / "opt" / "profiles" / "v12_sfdev_eq4t512.toml"),
            "--internal-sf-exe", str(dev_win),
            "--sf-eval-file", str(dev_nnue),
            "--opp-sf-threads", "4", "--opp-sf-hash", "512",
        ])
        eff_o = do["effective_configs"]["maxxen_a.toml"]
        check(Path(json.loads(eff_o["engines.stockfish"]["eval_file"])).resolve() == dev_nnue.resolve(),
              "sf-eval-file sets engines.stockfish.eval_file")
        check(Path(do["internal_sf_eval_file"]).resolve() == dev_nnue.resolve(),
              "dry_run internal_sf_eval_file resolved")

        # 4I) M8 Triumvirate: config/maxxen_triumvirate.toml + maxxen_vs_tri
        #     matchup, generic --opp-exe/--opp-name/--opp-file support, and
        #     engines.triumviratus/new fusion keys in effective_configs summary.
        tri_linux = ROOT / "stage" / "tri_9.0" / "Triumviratus_9.0_linux_avx2"
        tri_win = rs.TRI_EXE

        # Overlay merge + effective summary includes engines.triumviratus and
        # new fusion keys.
        tri_overlay = (
            '[engines.triumviratus]\n'
            'enabled = true\n'
            'threads = 2\nhash_mb = 512\nmultipv = 3\nmove_overhead_ms = 30\n'
            'syzygy_probe_depth = 1\nsyzygy_50move_rule = 1\n\n'
            '[fusion]\n'
            'mode = "triumvirate"\nuse_tri_wdl = true\n'
            'w_tri_middlegame = 0.40\ntri_missing_penalty = 0.10\n'
            'tri_agreement_bonus = 0.02\ntri_ranker_compat = true\n'
        )
        merged_tri = rs.merge_toml_text(
            (ROOT / "config" / "maxxen_triumvirate.toml").read_text(encoding="utf-8"),
            [tri_overlay],
        )
        tri_cfg = tmpdir / "tri_merge_test.toml"
        tri_cfg.write_text(merged_tri, encoding="utf-8")
        tri_summ = rs.effective_config_summary(tri_cfg)
        check(tri_summ["engines.triumviratus"]["threads"] == "2", "tri summary threads")
        check(tri_summ["engines.triumviratus"]["multipv"] == "3", "tri summary multipv override")
        check(tri_summ["engines.triumviratus"]["syzygy_probe_depth"] == "1", "tri summary probe depth")
        check(tri_summ["fusion"]["mode"] == '"triumvirate"', "tri summary fusion mode")
        check(tri_summ["fusion"]["use_tri_wdl"] == "true", "tri summary use_tri_wdl")
        check(tri_summ["fusion"]["w_tri_middlegame"] == "0.40", "tri summary w_tri_middlegame")
        check(tri_summ["fusion"]["tri_missing_penalty"] == "0.10", "tri summary tri_missing_penalty")
        check(tri_summ["fusion"]["tri_agreement_bonus"] == "0.02", "tri summary tri_agreement_bonus")
        check(tri_summ["fusion"]["tri_ranker_compat"] == "true", "tri summary tri_ranker_compat")

        name_p = "_test_m8_maxxen_vs_tri"
        created.append(ROOT / "bench" / "results" / name_p)
        dp = dry_run([
            "--name", name_p, "--matchup", "maxxen_vs_tri", "--games", "8", "--st", "1.0",
            "--book", str(rs.UHO200_BOOK),
            "--base-config", str(ROOT / "config" / "maxxen_triumvirate.toml"),
            "--internal-sf-exe", str(dev_win),
            "--internal-tri-exe", str(tri_linux),
            "--tri-threads", "2", "--tri-hash", "512", "--tri-multipv", "2",
            "--opp-exe", str(tri_linux), "--opp-name", "Triumviratus9",
            "--opp-sf-threads", "4", "--opp-sf-hash", "512", "--opp-sf-option", "MultiPV=1",
            "--syzygy-dir", "", "--opp-syzygy-dir", "",
        ])
        eff_p = dp["effective_configs"]["maxxen_a.toml"]
        check(dp["matchup"] == "maxxen_vs_tri", "maxxen_vs_tri matchup echoed")
        check(dp["opponent_kind"] == "triumviratus", "opponent_kind triumviratus")
        check(Path(dp["opponent_exe"]).resolve() == tri_linux.resolve(), "opponent_exe = --opp-exe tri")
        check(dp["opponent_name"] == "Triumviratus9", "opponent_name override")
        check(Path(dp["internal_tri_exe"]).resolve() == tri_linux.resolve(), "internal_tri_exe resolved")
        check(eff_p["fusion"]["mode"] == '"triumvirate"', "maxxen_a.toml fusion mode triumvirate")
        check(eff_p["engines.triumviratus"]["enabled"] == "true", "tri enabled in maxxen_a.toml")
        check(Path(json.loads(eff_p["engines.triumviratus"]["path"])).resolve() == tri_linux.resolve(),
              "--internal-tri-exe overrides tri path")
        check(eff_p["engines.triumviratus"]["threads"] == "2" and
              eff_p["engines.triumviratus"]["hash_mb"] == "512" and
              eff_p["engines.triumviratus"]["multipv"] == "2", "tri threads/hash/multipv")
        check(eff_p["engines.stockfish"]["threads"] == "2" and
              eff_p["engines.stockfish"]["hash_mb"] == "512", "tri profile internal SF 2T/512")
        check(eff_p["engines.lc0"]["enabled"] == "false", "tri profile lc0 disabled")
        check(eff_p["ranker"]["enabled"] == "false", "tri profile ranker disabled")
        check(eff_p["fusion"]["w_sf_middlegame"] == "0.55" and
              eff_p["fusion"]["w_tri_middlegame"] == "0.45", "tri profile weights")
        check(eff_p["fusion"]["tri_agreement_bonus"] == "0.01" and
              eff_p["fusion"]["tri_ranker_compat"] == "false", "tri fusion knobs")
        check(eff_p["fusion"]["syzygy_dir"] == '""', "tri --syzygy-dir override")
        check(any("Triumviratus9" in str(x) for x in dp["cmd"]), "cmd has Triumviratus9 opponent name")
        check(any("MultiPV=1" in str(x) for x in dp["cmd"]), "cmd has opponent MultiPV=1")
        check(any(str(tri_linux) in str(x) for x in dp["cmd"]), "cmd opponent uses tri_linux")
        check(Path(json.loads(eff_p["engines.stockfish"]["path"])).resolve() == dev_win.resolve(),
              "config internal SF dev")

        # SF-dev wrapper vs Tri 9.0: internal SF dev 4T, base maxxen_sf_dev.toml,
        # opponent Tri default TRI_EXE, Syzygy off.
        name_q = "_test_m8_sfdev_vs_tri"
        created.append(ROOT / "bench" / "results" / name_q)
        dq = dry_run([
            "--name", name_q, "--matchup", "maxxen_vs_tri", "--games", "8", "--st", "1.0",
            "--book", str(rs.UHO200_BOOK),
            "--base-config", str(ROOT / "config" / "maxxen_sf_dev.toml"),
            "--internal-sf-exe", str(dev_win),
            "--opp-sf-threads", "4", "--opp-sf-hash", "512", "--opp-sf-option", "MultiPV=1",
            "--syzygy-dir", "", "--opp-syzygy-dir", "",
        ])
        eff_q = dq["effective_configs"]["maxxen_a.toml"]
        check(dq["opponent_kind"] == "triumviratus", "sfdev_vs_tri opponent_kind")
        check(Path(dq["opponent_exe"]).resolve() == tri_win.resolve(), "sfdev_vs_tri default opponent TRI_EXE")
        check(dq["opponent_name"] == "Triumviratus9", "sfdev_vs_tri default opp name")
        check(eff_q["engines.lc0"]["enabled"] == "false" and eff_q["ranker"]["enabled"] == "false",
              "sfdev_vs_tri lc0/ranker off")
        check(eff_q["engines.stockfish"]["multipv"] == "1", "sfdev_vs_tri internal SF MPV1")
        check(eff_q["fusion"]["syzygy_dir"] == '""', "sfdev_vs_tri syzygy off")

        # Generic opponent --matchup maxxen_vs_opp with --opp-file EvalFile.
        name_r = "_test_m8_vs_opp_generic"
        created.append(ROOT / "bench" / "results" / name_r)
        dr = dry_run([
            "--name", name_r, "--matchup", "maxxen_vs_opp", "--games", "2", "--st", "1.0",
            "--book", str(rs.UHO200_BOOK),
            "--base-config", str(ROOT / "config" / "maxxen_triumvirate.toml"),
            "--internal-sf-exe", str(dev_win),
            "--internal-tri-exe", str(tri_win),
            "--opp-exe", str(dev_win), "--opp-name", "LatestSF",
            "--opp-file", str(dev_nnue),
            "--opp-sf-threads", "4", "--opp-sf-hash", "512", "--opp-sf-option", "MultiPV=1",
            "--syzygy-dir", "", "--opp-syzygy-dir", "",
        ])
        check(dr["opponent_kind"] == "generic", "generic opponent_kind")
        check(dr["opponent_name"] == "LatestSF", "generic opponent_name")
        check(Path(dr["opponent_exe"]).resolve() == dev_win.resolve(), "generic opponent_exe")
        check(Path(dr["opponent_file"]).resolve() == dev_nnue.resolve(), "generic opponent_file")
        check(dr["opp_sf_options"].get("EvalFile") == str(dev_nnue.resolve()) or
              Path(dr["opp_sf_options"].get("EvalFile", "")).resolve() == dev_nnue.resolve(),
              "opp EvalFile option set from --opp-file")
        check(any("option.EvalFile=" in str(x) for x in dr["cmd"]), "cmd has option.EvalFile")
        check(any("option.MultiPV=1" in str(x) for x in dr["cmd"]), "cmd has generic MultiPV=1")

        # 4J) M8 Option B automatic SF-only thread-budget profile: --thread-budget N
        #     appends CLI arg, dry-run predicts the SF-only branch/threads, and
        #     run_sprt preserves maxxen_auto.toml's SF-only base values.
        auto_cfg = ROOT / "config" / "maxxen_auto.toml"
        name_s = "_test_m8_auto_4t"
        created.append(ROOT / "bench" / "results" / name_s)
        da4 = dry_run([
            "--name", name_s, "--matchup", "maxxen_vs_sf", "--games", "8", "--st", "1.0",
            "--book", str(rs.UHO200_BOOK),
            "--base-config", str(auto_cfg),
            "--internal-sf-exe", str(dev_win),
            "--internal-tri-exe", str(tri_win),
            "--sf-exe", str(dev_win), "--opp-name", "StockfishDev",
            "--thread-budget", "4",
            "--opp-sf-threads", "4", "--opp-sf-hash", "512", "--opp-sf-option", "MultiPV=1",
            "--syzygy-dir", "", "--opp-syzygy-dir", "",
        ])
        eff_a4 = da4["effective_configs"]["maxxen_a.toml"]
        check(da4["thread_budget"] == 4, "auto 4T dry_run thread_budget=4")
        check(da4["thread_budget_resolved"] == 4, "auto 4T resolved budget=4")
        check(da4["auto_thread_profile"] is True, "auto 4T auto_thread_profile=true")
        check(da4["auto_branch_expected"] == "sf_only", "auto 4T predicted sf_only branch")
        check(da4["auto_runtime_summary_expected"] ==
              "auto_thread_profile budget=4 branch=sf_only sf_threads=4 mpv=1 tri=off mode=hybrid",
              "auto 4T runtime summary expected")
        cmd_a4 = [str(x) for x in da4["cmd"]]
        check("arg=--thread-budget" in cmd_a4 and
              cmd_a4[cmd_a4.index("arg=--thread-budget") + 1] == "arg=4",
              "auto 4T cmd passes --thread-budget 4")
        check(eff_a4["engine"]["auto_thread_profile"] == "true", "auto cfg summary auto_thread_profile")
        check(eff_a4["engine"]["auto_8t_min_threads"] == "8", "auto cfg summary auto_8t_min_threads")
        check(eff_a4["engine"]["auto_sf_4t_threads"] == "4", "auto cfg summary auto_sf_4t_threads")
        check(eff_a4["engine"]["auto_sf_8t_threads"] == "8", "auto cfg summary auto_sf_8t_threads")
        check(eff_a4["engine"]["auto_sf_multipv"] == "1", "auto cfg summary auto_sf_multipv")
        # run_sprt must not clobber maxxen_auto.toml's SF-only base values.
        check(eff_a4["fusion"]["mode"] == '"hybrid"', "auto cfg fusion mode hybrid preserved")
        check(eff_a4["engines.stockfish"]["threads"] == "4" and
              eff_a4["engines.stockfish"]["hash_mb"] == "512" and
              eff_a4["engines.stockfish"]["multipv"] == "1",
              "auto cfg SF 4T/512 MPV1 preserved")
        check(eff_a4["engines.triumviratus"]["enabled"] == "false",
              "auto cfg triumviratus stays disabled")
        check(eff_a4["engines.lc0"]["enabled"] == "false" and eff_a4["ranker"]["enabled"] == "false",
              "auto cfg lc0/ranker off")
        check(eff_a4["fusion"]["syzygy_dir"] == '""', "auto cfg syzygy off via CLI")

        name_t = "_test_m8_auto_8t"
        created.append(ROOT / "bench" / "results" / name_t)
        da8 = dry_run([
            "--name", name_t, "--matchup", "maxxen_vs_tri", "--games", "8", "--st", "1.0",
            "--book", str(rs.UHO200_BOOK),
            "--base-config", str(auto_cfg),
            "--internal-sf-exe", str(dev_win),
            "--internal-tri-exe", str(tri_win),
            "--opp-exe", str(tri_win), "--opp-name", "Triumviratus9",
            "--thread-budget", "8",
            "--opp-sf-threads", "4", "--opp-sf-hash", "512", "--opp-sf-option", "MultiPV=1",
            "--syzygy-dir", "", "--opp-syzygy-dir", "",
        ])
        check(da8["thread_budget"] == 8 and da8["thread_budget_resolved"] == 8, "auto 8T budget=8")
        check(da8["auto_thread_profile"] is True, "auto 8T auto_thread_profile=true")
        check(da8["auto_branch_expected"] == "sf_only", "auto 8T predicted sf_only branch")
        check(da8["auto_runtime_summary_expected"] ==
              "auto_thread_profile budget=8 branch=sf_only sf_threads=8 mpv=1 tri=off mode=hybrid",
              "auto 8T runtime summary expected")
        cmd_a8 = [str(x) for x in da8["cmd"]]
        check("arg=--thread-budget" in cmd_a8 and
              cmd_a8[cmd_a8.index("arg=--thread-budget") + 1] == "arg=8",
              "auto 8T cmd passes --thread-budget 8")
        eff_a8 = da8["effective_configs"]["maxxen_a.toml"]
        check(eff_a8["fusion"]["mode"] == '"hybrid"' and
              eff_a8["engines.triumviratus"]["enabled"] == "false",
              "auto 8T base config keeps hybrid mode tri off (runtime picks SF 8T)")

        name_t12 = "_test_m8_auto_12t"
        created.append(ROOT / "bench" / "results" / name_t12)
        da12 = dry_run([
            "--name", name_t12, "--matchup", "maxxen_vs_sf", "--games", "2", "--st", "1.0",
            "--book", str(rs.UHO200_BOOK),
            "--base-config", str(auto_cfg),
            "--thread-budget", "12",
        ])
        check(da12["auto_branch_expected"] == "sf_only", "auto 12T predicted sf_only branch")
        check(da12["auto_runtime_summary_expected"] ==
              "auto_thread_profile budget=12 branch=sf_only sf_threads=8 mpv=1 tri=off mode=hybrid",
              "auto 12T runtime summary uses auto_sf_8t_threads=8")

        name_u = "_test_m8_auto_2t"
        created.append(ROOT / "bench" / "results" / name_u)
        da2 = dry_run([
            "--name", name_u, "--matchup", "maxxen_vs_sf", "--games", "2", "--st", "1.0",
            "--book", str(rs.UHO200_BOOK),
            "--base-config", str(auto_cfg),
            "--thread-budget", "2",
        ])
        check(da2["auto_branch_expected"] == "sf_only", "auto 2T predicted sf_only")
        check(da2["auto_runtime_summary_expected"] ==
              "auto_thread_profile budget=2 branch=sf_only sf_threads=2 mpv=1 tri=off mode=hybrid",
              "auto 2T runtime summary uses min(4,2)=2")

        # CLI --thread-budget wins over env MAXXEN_THREAD_BUDGET; env is used when no CLI.
        name_te = "_test_m8_auto_cli_over_env"
        created.append(ROOT / "bench" / "results" / name_te)
        da_env = dry_run([
            "--name", name_te, "--matchup", "maxxen_vs_sf", "--games", "2", "--st", "1.0",
            "--book", str(rs.UHO200_BOOK),
            "--base-config", str(auto_cfg),
            "--thread-budget", "8",
        ], env_extra={"MAXXEN_THREAD_BUDGET": "2"})
        check(da_env["thread_budget"] == 8 and da_env["thread_budget_resolved"] == 8,
              "auto CLI budget 8 wins over env 2")
        check(da_env["auto_runtime_summary_expected"] ==
              "auto_thread_profile budget=8 branch=sf_only sf_threads=8 mpv=1 tri=off mode=hybrid",
              "auto CLI over env summary")
        name_te2 = "_test_m8_auto_env_only"
        created.append(ROOT / "bench" / "results" / name_te2)
        da_env2 = dry_run([
            "--name", name_te2, "--matchup", "maxxen_vs_sf", "--games", "2", "--st", "1.0",
            "--book", str(rs.UHO200_BOOK),
            "--base-config", str(auto_cfg),
        ], env_extra={"MAXXEN_THREAD_BUDGET": "4"})
        check(da_env2["thread_budget"] is None and da_env2["thread_budget_resolved"] == 4,
              "auto env MAXXEN_THREAD_BUDGET=4 resolved when no CLI")
        check(da_env2["auto_runtime_summary_expected"] ==
              "auto_thread_profile budget=4 branch=sf_only sf_threads=4 mpv=1 tri=off mode=hybrid",
              "auto env-only summary")
        check("arg=--thread-budget" not in [str(x) for x in da_env2["cmd"]],
              "auto env-only cmd has no --thread-budget arg")

        # Non-auto config: no auto metadata / no --thread-budget arg unless passed.
        name_v = "_test_m8_nonauto_nobudget"
        created.append(ROOT / "bench" / "results" / name_v)
        dv = dry_run([
            "--name", name_v, "--matchup", "maxxen_vs_sf", "--games", "2", "--st", "1.0",
            "--book", str(rs.UHO200_BOOK),
            "--base-config", str(ROOT / "config" / "maxxen_sf_dev.toml"),
            "--internal-sf-exe", str(dev_win),
        ])
        check(dv["auto_thread_profile"] is False, "non-auto dry_run auto_thread_profile=false")
        check(dv["thread_budget"] is None, "non-auto dry_run thread_budget None")
        check(dv["auto_branch_expected"] is None and dv["auto_runtime_summary_expected"] is None,
              "non-auto dry_run no predicted branch")
        check("arg=--thread-budget" not in [str(x) for x in dv["cmd"]],
              "non-auto cmd has no --thread-budget without flag")
        name_w = "_test_m8_nonauto_budget"
        created.append(ROOT / "bench" / "results" / name_w)
        dw = dry_run([
            "--name", name_w, "--matchup", "maxxen_vs_sf", "--games", "2", "--st", "1.0",
            "--book", str(rs.UHO200_BOOK),
            "--base-config", str(ROOT / "config" / "maxxen_sf_dev.toml"),
            "--internal-sf-exe", str(dev_win),
            "--thread-budget", "4",
        ])
        check(dw["thread_budget"] == 4, "non-auto with flag records thread_budget")
        check(dw["auto_thread_profile"] is False and dw["auto_branch_expected"] is None,
              "non-auto with flag still no auto branch")
        check("arg=--thread-budget" in [str(x) for x in dw["cmd"]],
              "non-auto with flag still passes --thread-budget arg")
    finally:
        for p in created:
            shutil.rmtree(p, ignore_errors=True)
        shutil.rmtree(tmpdir, ignore_errors=True)

    print("RUN_SPRT_CONFIG_UNIT_TESTS_PASS")
    print("VERDICT: PASS")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except AssertionError as e:
        print(f"RUN_SPRT_CONFIG_UNIT_TESTS_FAIL: {e}")
        raise SystemExit(1)
