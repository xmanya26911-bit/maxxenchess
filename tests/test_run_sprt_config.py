#!/usr/bin/env python3
"""Unit/dry-run tests for run_sprt.py multiplexing / Lc0 config / opponent Lc0 options."""
from __future__ import annotations

import json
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


def dry_run(args: list[str]) -> dict:
    cmd = [sys.executable, str(ROOT / "scripts" / "run_sprt.py"), *args, "--dry-run"]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=60, cwd=str(ROOT))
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
