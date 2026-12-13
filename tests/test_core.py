"""Unit tests for BloxBar core modules (log parser, code extractor, config, Win32 structs)."""

from __future__ import annotations

import ctypes
import tempfile
import unittest
from pathlib import Path

from bloxbar.code_finder import (
    clean_game_name,
    extract_codes_from_description,
    extract_codes_from_html,
)
from bloxbar.config import ConfigStore, KeybindData, MacroData
from bloxbar.roblox_watcher import parse_join_from_lines
from bloxbar import win32_input


class TestRobloxLogParser(unittest.TestCase):
    def test_parses_join_and_loadtime_lines(self) -> None:
        sample = [
            "2026-12-13T01:06:33.588Z,11151.5,a17c,6 [FLog::Output] ! Joining game 'edfb0e3b-43db-4667-bcd9-d8537cbc8b00' place 103216309503071 at 10.208.10.198",
            "2026-12-13T01:06:33.588Z,11151.5,a17c,6 [FLog::GameJoinLoadTime] Report game_join_loadtime: placeid:103216309503071, join_time:0.31, universeid:10768894927, referral_page:Home",
        ]
        place_id, universe_id, job_id = parse_join_from_lines(sample)
        self.assertEqual(place_id, "103216309503071")
        self.assertEqual(universe_id, "10768894927")
        self.assertEqual(job_id, "edfb0e3b-43db-4667-bcd9-d8537cbc8b00")

    def test_latest_join_overrides_older(self) -> None:
        sample = [
            "! Joining game 'aaa' place 111 at 1.2.3.4",
            "Report game_join_loadtime: placeid:111, universeid:222",
            "! Joining game 'bbb' place 333 at 1.2.3.4",
        ]
        place_id, universe_id, job_id = parse_join_from_lines(sample)
        self.assertEqual(place_id, "333")
        self.assertIsNone(universe_id)
        self.assertEqual(job_id, "bbb")


class TestCodeFinder(unittest.TestCase):
    def test_clean_game_name(self) -> None:
        self.assertEqual(clean_game_name("[UPD 24] 🍎 Blox Fruits (2x XP)"), "Blox Fruits")
        self.assertEqual(clean_game_name("🔥 Dress To Impress | WINTER"), "Dress To Impress")

    def test_extract_codes_from_description(self) -> None:
        desc = 'Welcome! Use code "RELEASE2026" for 500 Gems! New code: 100KLIKES!'
        codes = extract_codes_from_description(desc)
        found = {c.code for c in codes}
        self.assertIn("RELEASE2026", found)
        self.assertIn("100KLIKES!", found)

    def test_extract_active_html_and_skip_expired(self) -> None:
        html = """
        <html><body><article>
            <h2>Working Blox Fruits Codes</h2>
            <ul>
                <li><strong>SUB2GAMERROBOT_EXP1</strong> - 30 minutes of 2x EXP (NEW)</li>
                <li><strong>KITT_RESET</strong> – Stat Reset</li>
            </ul>
            <h2>Expired Codes</h2>
            <ul>
                <li><strong>OLD_DEAD_CODE</strong> - Expired reward</li>
            </ul>
        </article></body></html>
        """
        codes = extract_codes_from_html(html, "example.com", "https://example.com/codes")
        names = [c.code for c in codes]
        self.assertIn("SUB2GAMERROBOT_EXP1", names)
        self.assertIn("KITT_RESET", names)
        self.assertNotIn("OLD_DEAD_CODE", names)
        first = next(c for c in codes if c.code == "SUB2GAMERROBOT_EXP1")
        self.assertTrue(first.is_new)


class TestConfigStore(unittest.TestCase):
    def test_save_and_reload(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            store = ConfigStore(path=cfg_path)
            store.macros["TestMacro"] = MacroData(
                name="TestMacro",
                events=[{"kind": "key_down", "delay": 0.0, "key": "e", "x": 0, "y": 0}],
                loop_count=3,
                speed=1.5,
            )
            store.keybinds.append(
                KeybindData(id="k1", trigger="mouse_x1", action_type="remap_key", target="space")
            )
            store.mark_code_used("univ_123", "FREEGEMS", True)
            store.save()

            reloaded = ConfigStore(path=cfg_path)
            self.assertIn("TestMacro", reloaded.macros)
            self.assertEqual(reloaded.macros["TestMacro"].loop_count, 3)
            self.assertEqual(len(reloaded.keybinds), 1)
            self.assertEqual(reloaded.keybinds[0].target, "space")
            self.assertTrue(reloaded.is_code_used("univ_123", "FREEGEMS"))


class TestWin32InputStruct(unittest.TestCase):
    def test_input_struct_size_on_64bit(self) -> None:
        expected = 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28
        self.assertEqual(ctypes.sizeof(win32_input.INPUT), expected)


if __name__ == "__main__":
    unittest.main()
