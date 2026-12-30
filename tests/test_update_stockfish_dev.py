#!/usr/bin/env python3
"""Unit tests for scripts/update_stockfish_dev.py (stdlib only, no network)."""
from __future__ import annotations

import importlib.util
import json
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
UPDATER_PATH = REPO_ROOT / "scripts" / "update_stockfish_dev.py"
FETCH_PATH = REPO_ROOT / "scripts" / "fetch_stockfish_dev.py"
LOCK_PATH = REPO_ROOT / "config" / "stockfish_dev.lock.json"

spec = importlib.util.spec_from_file_location("update_stockfish_dev", UPDATER_PATH)
assert spec and spec.loader
upd = importlib.util.module_from_spec(spec)
sys.modules["update_stockfish_dev"] = upd
spec.loader.exec_module(upd)


def _asset(name: str, url: str = "https://example.invalid/a") -> dict:
    return {"name": name, "browser_download_url": url, "digest": "sha256:" + "0" * 64}


def _release(tag: str, published: str, *, draft: bool = False, assets: list[str] | None = None) -> dict:
    names = assets if assets is not None else [
        upd.WINDOWS_ASSET_NAME,
        upd.LINUX_ASSET_NAME,
    ]
    return {
        "tag_name": tag,
        "name": tag,
        "draft": draft,
        "prerelease": "-dev-" in tag,
        "published_at": published,
        "html_url": f"https://github.com/official-stockfish/Stockfish/releases/tag/{tag}",
        "assets": [_asset(n) for n in names],
    }


class UpdateStockfishDevTests(unittest.TestCase):
    def test_current_pin_matches_fetch_script(self) -> None:
        lock = upd.load_lock(LOCK_PATH)
        self.assertIsNotNone(lock)
        assert lock is not None
        fetch_text = FETCH_PATH.read_text(encoding="utf-8")
        self.assertIn(upd.BEGIN_MARKER, fetch_text)
        self.assertIn(upd.END_MARKER, fetch_text)
        self.assertEqual(upd.update_fetch_script_text(fetch_text, lock), fetch_text)

    def test_select_latest_release_skips_drafts_and_non_universal(self) -> None:
        releases = [
            _release("stockfish-dev-20260101-aaa", "2026-01-01T00:00:00Z", draft=True),
            _release("stockfish-dev-20261231-bbb", "2026-12-31T00:00:00Z", assets=[upd.WINDOWS_ASSET_NAME]),
            _release("sf_19", "2026-09-05T08:33:17Z"),
            _release(
                "sf_18",
                "2026-01-31T14:33:53Z",
                assets=["stockfish-windows-x86-64-avx2.zip", "stockfish-ubuntu-x86-64-avx2.tar"],
            ),
            _release("stockfish-dev-20261230-ccc", "2026-12-30T12:00:00Z"),
            _release("stockfish-dev-20261229-ddd", "2026-12-29T17:45:24Z"),
        ]
        chosen = upd.select_latest_release(releases)
        self.assertEqual(chosen["tag_name"], "stockfish-dev-20261230-ccc")

    def test_select_latest_release_prefers_published_time(self) -> None:
        releases = [
            _release("stockfish-dev-20261229-aaa", "2026-12-29T17:45:24Z"),
            _release("stockfish-dev-20261230-bbb", "2026-12-30T01:00:00Z"),
        ]
        self.assertEqual(upd.select_latest_release(releases)["tag_name"], "stockfish-dev-20261230-bbb")

    def test_select_latest_release_errors_without_universal(self) -> None:
        releases = [_release("sf_18", "2026-01-31T14:33:53Z", assets=["stockfish-windows-x86-64-avx2.zip"])]
        with self.assertRaises(upd.UpdateError):
            upd.select_latest_release(releases)

    def test_update_fetch_script_text_generates_valid_updated_module(self) -> None:
        lock = upd.load_lock(LOCK_PATH)
        assert lock is not None
        fake = json.loads(json.dumps(lock))
        fake["release_tag"] = "stockfish-dev-20991231-deadbeef"
        fake["uci_id_name"] = "Stockfish dev-20991231-deadbeef"
        fake["assets"]["windows"]["archive_sha256"] = "1" * 64
        fake["assets"]["windows"]["binary_sha256"] = "2" * 64
        fake["assets"]["windows"]["member_name"] = "stockfish-windows-x86-64-universal.exe"
        fake["assets"]["linux"]["archive_sha256"] = "3" * 64
        fake["assets"]["linux"]["binary_sha256"] = "4" * 64
        fake["assets"]["linux"]["member_name"] = "stockfish-linux-x86-64-universal"
        old_text = FETCH_PATH.read_text(encoding="utf-8")
        new_text = upd.update_fetch_script_text(old_text, fake)
        self.assertNotEqual(new_text, old_text)
        self.assertIn('RELEASE_TAG = "stockfish-dev-20991231-deadbeef"', new_text)
        self.assertIn('EXPECTED_UCI_ID = "id name Stockfish dev-20991231-deadbeef"', new_text)
        # Idempotent re-application.
        self.assertEqual(upd.update_fetch_script_text(new_text, fake), new_text)
        # Must remain valid Python and expose the updated constants.
        ns: dict = {"__file__": str(FETCH_PATH), "__name__": "fetch_stockfish_dev_test"}
        exec(compile(new_text, str(FETCH_PATH), "exec"), ns)
        self.assertEqual(ns["RELEASE_TAG"], "stockfish-dev-20991231-deadbeef")
        self.assertEqual(ns["EXPECTED_UCI_ID"], "id name Stockfish dev-20991231-deadbeef")
        self.assertEqual(
            ns["ASSETS"]["windows"]["url"],
            "https://github.com/official-stockfish/Stockfish/releases/download/"
            "stockfish-dev-20991231-deadbeef/stockfish-windows-x86-64-universal.zip",
        )
        self.assertEqual(ns["ASSETS"]["windows"]["archive_sha256"], "1" * 64)
        self.assertEqual(ns["ASSETS"]["linux"]["binary_sha256"], "4" * 64)
        self.assertTrue(ns["ASSETS"]["linux"]["needs_chmod"])
        self.assertFalse(ns["ASSETS"]["windows"]["needs_chmod"])

    def test_parse_uci_id(self) -> None:
        stdout = "info string hash\nid name Stockfish dev-20991231-deadbeef\nid author Stockfish\nuciok\n"
        self.assertEqual(upd.parse_uci_id(stdout), "Stockfish dev-20991231-deadbeef")
        with self.assertRaises(upd.UpdateError):
            upd.parse_uci_id("uciok\n")
        with self.assertRaises(upd.UpdateError):
            upd.parse_uci_id("id name A\nid name B\nuciok\n")

    def test_render_pin_block_ends_with_marker(self) -> None:
        lock = upd.load_lock(LOCK_PATH)
        assert lock is not None
        block = upd.render_pin_block(lock)
        self.assertTrue(block.startswith(upd.BEGIN_MARKER))
        self.assertTrue(block.endswith(upd.END_MARKER))
        self.assertIn("f\"{RELEASE_BASE_URL}/", block)


if __name__ == "__main__":
    unittest.main(verbosity=2)
