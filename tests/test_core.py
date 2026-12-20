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


class TestProcessLifecycleAndAI(unittest.TestCase):
    def test_single_instance_mutex(self) -> None:
        from bloxbar.process_lifecycle import SingleInstanceGuard, is_mutex_active

        name = "Local\\BloxBarUnitTestMutex_9981"
        g1 = SingleInstanceGuard(name)
        g2 = SingleInstanceGuard(name)
        try:
            self.assertTrue(g1.acquire())
            self.assertTrue(is_mutex_active(name))
            self.assertFalse(g2.acquire())
            self.assertTrue(g2.already_running)
        finally:
            g2.release()
            g1.release()

    def test_is_roblox_running_returns_bool(self) -> None:
        from bloxbar.process_lifecycle import (
            get_roblox_client_pids,
            is_roblox_fully_closed,
            is_roblox_running,
        )

        running = is_roblox_running()
        closed = is_roblox_fully_closed()
        pids = get_roblox_client_pids()
        self.assertIsInstance(running, bool)
        self.assertIsInstance(closed, bool)
        self.assertIsInstance(pids, set)
        if running:
            self.assertFalse(closed)
            self.assertTrue(len(pids) >= 1)

    def test_ai_outcome_analysis_and_numpy_policy(self) -> None:
        import numpy as np
        from bloxbar import ai_recorder
        from bloxbar.ai_agent import NumpyVisualPolicy

        # Build synthetic 12-frame gameplay demo where pressing 'e' triggers a strong HUD popup
        n = 12
        frames = np.full((n, ai_recorder.FRAME_H, ai_recorder.FRAME_W, 3), 40, dtype=np.uint8)
        actions = np.zeros((n, ai_recorder.NUM_ACTIONS), dtype=np.float32)
        clicks = np.full((n, 2), 0.5, dtype=np.float32)
        has_click = np.zeros((n,), dtype=np.uint8)

        e_idx = ai_recorder.ACTION_INDEX["e"]
        w_idx = ai_recorder.ACTION_INDEX["w"]
        actions[2, e_idx] = 1.0
        actions[7, e_idx] = 1.0
        actions[:, w_idx] = 1.0
        # Bright HUD banner flash right after pressing E
        frames[3, :14, :, :] = 230
        frames[8, :14, :, :] = 230

        analysis, weights, goal_targets = ai_recorder.analyze_demonstration(
            "TestDemo", "TestGame", frames, actions, fps=4.0
        )
        self.assertEqual(analysis.frame_count, n)
        self.assertTrue(any(s.action == "e" for s in analysis.top_actions))
        self.assertEqual(len(weights), n)
        self.assertEqual(len(goal_targets), n)

        with tempfile.TemporaryDirectory() as tmp:
            old_dir = ai_recorder.AI_DEMOS_DIR
            ai_recorder.AI_DEMOS_DIR = Path(tmp)
            try:
                saved = ai_recorder.save_demonstration(
                    "TestDemo", frames, actions, clicks, has_click, weights, goal_targets, analysis
                )
                pol = NumpyVisualPolicy(saved.stem)
                probs, xy, val = pol.predict(frames[2], frames[1])
                self.assertEqual(len(probs), ai_recorder.NUM_ACTIONS)
                self.assertGreater(probs[w_idx], 0.5)
                self.assertEqual(len(xy), 2)
                self.assertGreaterEqual(val, 0.0)
            finally:
                ai_recorder.AI_DEMOS_DIR = old_dir

    def test_hf_vlm_presets_and_mini_peek_state(self) -> None:
        from bloxbar.hf_vlm import HF_VLM_PRESETS, HFGameplayVLM

        ids = [m[0] for m in HF_VLM_PRESETS]
        self.assertIn("Qwen/Qwen3-VL-8B-Instruct", ids)
        self.assertIn("Qwen/Qwen3-VL-4B-Instruct", ids)
        vlm = HFGameplayVLM()
        self.assertFalse(vlm.is_loaded)

    def test_autofill_detects_textbox_plus_redeem_and_rejects_redeem_alone(self) -> None:
        import cv2
        import numpy as np
        from bloxbar.code_autofill import CodeAutoFiller

        filler = CodeAutoFiller()

        # Case 1: Placeholder text box ("Enter Code") next to green "Redeem" button
        img1 = np.full((500, 900, 3), 35, dtype=np.uint8)
        cv2.rectangle(img1, (180, 210), (500, 265), (245, 245, 245), -1)
        cv2.rectangle(img1, (180, 210), (500, 265), (120, 120, 120), 2)
        cv2.putText(img1, "Enter Code", (215, 248), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (90, 90, 90), 2)
        cv2.rectangle(img1, (520, 210), (690, 265), (60, 190, 70), -1)
        cv2.putText(img1, "Redeem", (540, 248), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 255, 255), 2)

        res1 = filler.detect_code_ui_in_image(img1)
        self.assertIsNotNone(res1)
        assert res1 is not None
        self.assertEqual(res1.detection_method, "ocr_pair")
        self.assertTrue(180 <= res1.textbox_xy[0] <= 500)
        self.assertTrue(520 <= res1.redeem_xy[0] <= 690)

        # Case 2: Completely EMPTY white TextBox next to green "Redeem" button
        img2 = np.full((500, 900, 3), 35, dtype=np.uint8)
        cv2.rectangle(img2, (180, 210), (500, 265), (245, 245, 245), -1)
        cv2.rectangle(img2, (180, 210), (500, 265), (140, 140, 140), 2)
        cv2.rectangle(img2, (520, 210), (690, 265), (60, 190, 70), -1)
        cv2.putText(img2, "Redeem", (540, 248), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 255, 255), 2)

        res2 = filler.detect_code_ui_in_image(img2)
        self.assertIsNotNone(res2)
        assert res2 is not None
        self.assertEqual(res2.detection_method, "ocr_plus_rect")
        self.assertTrue(180 <= res2.textbox_xy[0] <= 500)
        self.assertTrue(520 <= res2.redeem_xy[0] <= 690)

        # Case 3: "Redeem" button ALONE with NO text box next to it -> must NOT activate
        img3 = np.full((500, 900, 3), 35, dtype=np.uint8)
        cv2.rectangle(img3, (520, 210), (690, 265), (60, 190, 70), -1)
        cv2.putText(img3, "Redeem", (540, 248), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 255, 255), 2)

        res3 = filler.detect_code_ui_in_image(img3)
        self.assertIsNone(res3)

    def test_leave_game_resets_session(self) -> None:
        from bloxbar.roblox_watcher import parse_session_from_lines

        lines = [
            "! Joining game 'abc' place 12345 at 1.2.3.4",
            "Report game_join_loadtime: placeid:12345, universeid:67890",
            "[FLog::SingleSurfaceApp] returnToLuaAppInternal: ... App has been initialized, returning from game.",
        ]
        state, pid, uid, _job = parse_session_from_lines(lines)
        self.assertEqual(state, "left")
        self.assertIsNone(pid)
        self.assertIsNone(uid)

    def test_autoclicker_1ms_and_keyboard_and_antiafk_modes(self) -> None:
        from bloxbar.macro_engine import AntiAfkEngine, AutoClicker
        from bloxbar.config import MacroData

        ac = AutoClicker()
        ac.interval_ms = 1.0
        ac.input_type = "space"
        self.assertEqual(ac.interval_ms, 1.0)
        self.assertEqual(ac.input_type, "space")

        afk = AntiAfkEngine(get_macro=lambda n: MacroData(name=n, events=[]))
        afk.action = "move_click"
        self.assertEqual(afk.action, "move_click")
        afk.action = "macro"
        afk.macro_name = "Test"
        self.assertEqual(afk.macro_name, "Test")

    def test_interval_range_and_macro_jitter_persistence(self) -> None:
        from bloxbar.macro_engine import AutoClicker

        ac = AutoClicker()
        ac.interval_ms = 40.0
        ac.interval_max_ms = 90.0
        ac.use_range = True
        samples = [ac.next_interval_ms() for _ in range(30)]
        self.assertTrue(all(40.0 <= s <= 90.0 for s in samples))
        self.assertGreater(len(set(round(s, 2) for s in samples)), 1)

        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "cfg.json"
            st = ConfigStore(cfg)
            st.macros["JitMacro"] = MacroData(
                name="JitMacro", events=[], jitter_min_ms=15.0, jitter_max_ms=65.0
            )
            st.save()
            st2 = ConfigStore(cfg)
            self.assertEqual(st2.macros["JitMacro"].jitter_min_ms, 15.0)
            self.assertEqual(st2.macros["JitMacro"].jitter_max_ms, 65.0)


if __name__ == "__main__":
    unittest.main()
