"""Macro recorder/player, Auto-Clicker, and Anti-AFK engines using native Win32 input."""

from __future__ import annotations

import random
import threading
import time
from typing import Any, Callable

from pynput import keyboard, mouse

from .config import MacroData
from . import win32_input


def pynput_key_to_name(key: keyboard.Key | keyboard.KeyCode | None) -> str | None:
    """Convert a pynput key object into a normalized BloxBar key name."""
    if key is None:
        return None
    if isinstance(key, keyboard.Key):
        name = key.name.lower()
        mapping = {
            "cmd": "win",
            "cmd_l": "win",
            "cmd_r": "win",
            "alt_gr": "alt_r",
        }
        return mapping.get(name, name)
    if isinstance(key, keyboard.KeyCode):
        if key.char and key.char.isprintable():
            return key.char.lower()
        if key.vk is not None:
            # Handle Ctrl+letter or numpad virtual keys cleanly
            if 65 <= key.vk <= 90:
                return chr(key.vk).lower()
            if 48 <= key.vk <= 57:
                return chr(key.vk)
            if 112 <= key.vk <= 135:
                return f"f{key.vk - 111}"
    return None


def pynput_button_to_name(btn: mouse.Button) -> str:
    return btn.name.lower()


class MacroEngine:
    """Records and plays back keyboard & mouse macros with safe key-release cleanup."""

    def __init__(
        self,
        on_state_changed: Callable[[str], None] | None = None,
        on_record_count: Callable[[int], None] | None = None,
        ignore_keys: Callable[[], set[str]] | None = None,
    ) -> None:
        self._on_state_changed = on_state_changed
        self._on_record_count = on_record_count
        self._ignore_keys = ignore_keys or (lambda: {"f8"})

        self._recording = False
        self._record_mouse_moves = False
        self._recorded_events: list[dict[str, Any]] = []
        self._last_event_ts: float = 0.0
        self._last_move_ts: float = 0.0
        self._kb_listener: keyboard.Listener | None = None
        self._mouse_listener: mouse.Listener | None = None

        self._playing = False
        self._playing_name: str = ""
        self._play_stop = threading.Event()
        self._play_thread: threading.Thread | None = None
        self._lock = threading.Lock()

    @property
    def is_recording(self) -> bool:
        return self._recording

    @property
    def is_playing(self) -> bool:
        return self._playing

    @property
    def playing_name(self) -> str:
        return self._playing_name if self._playing else ""

    def _emit_state(self, status: str) -> None:
        if self._on_state_changed:
            try:
                self._on_state_changed(status)
            except Exception:
                pass

    def start_recording(self, record_mouse_moves: bool = False) -> None:
        if self._recording:
            return
        self.stop_playback()
        self._recording = True
        self._record_mouse_moves = record_mouse_moves
        self._recorded_events = []
        self._last_event_ts = time.perf_counter()
        self._last_move_ts = 0.0

        def _kb_filter(_msg: int, data: Any) -> bool:
            if getattr(data, "dwExtraInfo", 0) == win32_input.SYNTHETIC_EXTRA_INFO:
                return False
            return True

        def _mouse_filter(_msg: int, data: Any) -> bool:
            if getattr(data, "dwExtraInfo", 0) == win32_input.SYNTHETIC_EXTRA_INFO:
                return False
            return True

        self._kb_listener = keyboard.Listener(
            on_press=self._on_kb_press,
            on_release=self._on_kb_release,
            win32_event_filter=_kb_filter,
        )
        self._mouse_listener = mouse.Listener(
            on_click=self._on_mouse_click,
            on_move=self._on_mouse_move if record_mouse_moves else None,
            win32_event_filter=_mouse_filter,
        )
        self._kb_listener.start()
        self._mouse_listener.start()
        self._emit_state("recording")

    def stop_recording(self) -> list[dict[str, Any]]:
        if not self._recording:
            return []
        self._recording = False
        if self._kb_listener:
            self._kb_listener.stop()
            self._kb_listener = None
        if self._mouse_listener:
            self._mouse_listener.stop()
            self._mouse_listener = None

        with self._lock:
            events = list(self._recorded_events)
        # Drop a trailing lone mouse_down/mouse_up likely caused by clicking Stop in the UI
        if len(events) >= 2 and events[-1]["kind"] == "mouse_up" and events[-2]["kind"] == "mouse_down":
            if events[-1]["delay"] < 0.35:
                events = events[:-2]
        elif len(events) >= 1 and events[-1]["kind"] == "mouse_down":
            events = events[:-1]

        self._emit_state("idle")
        return events

    def _append_event(self, kind: str, key: str = "", x: int = 0, y: int = 0) -> None:
        if not self._recording:
            return
        now = time.perf_counter()
        with self._lock:
            delay = 0.0 if not self._recorded_events else max(0.0, round(now - self._last_event_ts, 4))
            self._last_event_ts = now
            self._recorded_events.append(
                {"kind": kind, "delay": delay, "key": key, "x": int(x), "y": int(y)}
            )
            count = len(self._recorded_events)
        if self._on_record_count:
            try:
                self._on_record_count(count)
            except Exception:
                pass

    def _on_kb_press(self, key: keyboard.Key | keyboard.KeyCode | None) -> None:
        name = pynput_key_to_name(key)
        if not name or name in self._ignore_keys():
            return
        self._append_event("key_down", key=name)

    def _on_kb_release(self, key: keyboard.Key | keyboard.KeyCode | None) -> None:
        name = pynput_key_to_name(key)
        if not name or name in self._ignore_keys():
            return
        self._append_event("key_up", key=name)

    def _on_mouse_click(self, x: int, y: int, button: mouse.Button, pressed: bool) -> None:
        btn = pynput_button_to_name(button)
        self._append_event("mouse_down" if pressed else "mouse_up", key=btn, x=x, y=y)

    def _on_mouse_move(self, x: int, y: int) -> None:
        now = time.perf_counter()
        if now - self._last_move_ts < 0.04:
            return
        self._last_move_ts = now
        self._append_event("mouse_move", x=x, y=y)

    def play_macro(self, macro: MacroData) -> None:
        if not macro.events:
            return
        if self._recording:
            self.stop_recording()
        self.stop_playback()

        self._play_stop.clear()
        self._playing = True
        self._playing_name = macro.name
        self._play_thread = threading.Thread(
            target=self._playback_worker,
            args=(macro,),
            name=f"MacroPlayer-{macro.name}",
            daemon=True,
        )
        self._play_thread.start()
        self._emit_state(f"playing:{macro.name}")

    def stop_playback(self) -> None:
        if not self._playing:
            return
        self._play_stop.set()
        if self._play_thread and self._play_thread.is_alive():
            self._play_thread.join(timeout=1.5)
        self._playing = False
        self._playing_name = ""
        self._emit_state("idle")

    def _sleep_interruptible(self, seconds: float) -> bool:
        """Sleep up to `seconds`, returning False early if stop was requested."""
        if seconds <= 0:
            return not self._play_stop.is_set()
        end = time.perf_counter() + seconds
        while True:
            if self._play_stop.is_set():
                return False
            remaining = end - time.perf_counter()
            if remaining <= 0:
                return True
            self._play_stop.wait(min(0.03, remaining))

    def _playback_worker(self, macro: MacroData) -> None:
        speed = max(0.1, min(10.0, float(macro.speed or 1.0)))
        loops = int(macro.loop_count)
        j_min = max(0.0, float(getattr(macro, "jitter_min_ms", 0.0)))
        j_max = max(0.0, float(getattr(macro, "jitter_max_ms", 0.0)))
        has_jitter = (j_max > 0.0) or (j_min > 0.0)
        lo_s, hi_s = (min(j_min, j_max) / 1000.0, max(j_min, j_max) / 1000.0)
        held_keys: set[str] = set()
        held_buttons: set[str] = set()

        try:
            iteration = 0
            while not self._play_stop.is_set():
                if loops > 0 and iteration >= loops:
                    break
                for ev in macro.events:
                    delay = float(ev.get("delay", 0.0)) / speed
                    if has_jitter:
                        delay += random.uniform(lo_s, hi_s)
                    if not self._sleep_interruptible(delay):
                        break
                    kind = ev.get("kind", "")
                    key = str(ev.get("key", ""))
                    x = int(ev.get("x", 0))
                    y = int(ev.get("y", 0))
                    if kind == "key_down":
                        if win32_input.send_key_down_roblox(key):
                            held_keys.add(key)
                    elif kind == "key_up":
                        win32_input.send_key_up_roblox(key)
                        held_keys.discard(key)
                    elif kind == "mouse_down":
                        win32_input.send_mouse_down_roblox(
                            key or "left",
                            x if (x or y) else None,
                            y if (x or y) else None,
                        )
                        held_buttons.add(key or "left")
                    elif kind == "mouse_up":
                        win32_input.send_mouse_up_roblox(
                            key or "left",
                            x if (x or y) else None,
                            y if (x or y) else None,
                        )
                        held_buttons.discard(key or "left")
                    elif kind == "mouse_move":
                        if win32_input.is_roblox_foreground():
                            win32_input.move_mouse(x, y)
                iteration += 1
                if loops == 0 or iteration < loops:
                    between = 0.05 + (random.uniform(lo_s, hi_s) if has_jitter else 0.0)
                    if not self._sleep_interruptible(between):
                        break
        finally:
            for k in list(held_keys):
                win32_input.send_key_up_roblox(k)
            for b in list(held_buttons):
                win32_input.send_mouse_up_roblox(b)
            self._playing = False
            self._playing_name = ""
            self._emit_state("idle")


class AutoClicker:
    """High-precision background auto-clicker & auto-keyer (down to 1 ms, Roblox-only)."""

    def __init__(self, on_state_changed: Callable[[bool], None] | None = None) -> None:
        self._on_state_changed = on_state_changed
        self.interval_ms: float = 80.0  # 1.0 ms (1000/s) to 10000.0 ms
        self.interval_max_ms: float = 120.0
        self.use_range: bool = False
        self.input_type: str = "mouse_left"  # "mouse_left", "mouse_right", "mouse_middle", or key name
        self.cps: float = 12.0
        self.button: str = "left"
        self.roblox_only: bool = True
        self._active = False
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def active(self) -> bool:
        return self._active

    def start(self) -> None:
        if self._active:
            return
        self._active = True
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="AutoClicker", daemon=True)
        self._thread.start()
        if self._on_state_changed:
            self._on_state_changed(True)

    def stop(self) -> None:
        if not self._active:
            return
        self._active = False
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        if self._on_state_changed:
            self._on_state_changed(False)

    def toggle(self) -> bool:
        if self._active:
            self.stop()
        else:
            self.start()
        return self._active

    def _precise_wait(self, seconds: float) -> None:
        if seconds <= 0.015:
            end = time.perf_counter() + seconds
            while not self._stop.is_set() and time.perf_counter() < end:
                pass
        else:
            self._stop.wait(seconds)

    def next_interval_ms(self) -> float:
        base = max(1.0, min(10000.0, float(self.interval_ms or (1000.0 / max(1.0, self.cps)))))
        if not self.use_range:
            return base
        hi_raw = max(1.0, min(10000.0, float(self.interval_max_ms or base)))
        lo, hi = min(base, hi_raw), max(base, hi_raw)
        return random.uniform(lo, hi)

    def _loop(self) -> None:
        while not self._stop.is_set():
            ms = self.next_interval_ms()
            interval = ms / 1000.0

            # Always route strictly to Roblox (SendInput when focused, PostMessageW when backgrounded)
            inp = (self.input_type or f"mouse_{self.button}").lower()
            if inp.startswith("mouse_"):
                btn = inp.split("_", 1)[1]
                hold = 0.0 if ms <= 5.0 else 0.004
                sent = win32_input.send_mouse_click_roblox(btn, hold_sec=hold)
            else:
                hold = 0.001 if ms <= 10.0 else 0.015
                sent = win32_input.tap_key_roblox(inp, hold_sec=hold)

            if sent:
                self._precise_wait(interval)
            else:
                self._stop.wait(0.25)


class AntiAfkEngine:
    """Keeps Roblox active (move+click or recorded macro) using Roblox-only background input."""

    def __init__(
        self,
        on_state_changed: Callable[[bool], None] | None = None,
        get_macro: Callable[[str], MacroData | None] | None = None,
    ) -> None:
        self._on_state_changed = on_state_changed
        self._get_macro = get_macro
        self.interval_sec: int = 120
        self.action: str = "move_click"  # "move_click", "macro", or "jump"
        self.macro_name: str = ""
        self.roblox_only: bool = True
        self._active = False
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def active(self) -> bool:
        return self._active

    def start(self) -> None:
        if self._active:
            return
        self._active = True
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="AntiAfk", daemon=True)
        self._thread.start()
        if self._on_state_changed:
            self._on_state_changed(True)

    def stop(self) -> None:
        if not self._active:
            return
        self._active = False
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        if self._on_state_changed:
            self._on_state_changed(False)

    def toggle(self) -> bool:
        if self._active:
            self.stop()
        else:
            self.start()
        return self._active

    def _run_macro_once(self, macro: MacroData) -> None:
        speed = max(0.1, min(10.0, float(macro.speed or 1.0)))
        held_keys: set[str] = set()
        held_btns: set[str] = set()
        try:
            for ev in macro.events:
                if self._stop.is_set():
                    break
                delay = float(ev.get("delay", 0.0)) / speed
                if delay > 0 and self._stop.wait(delay):
                    break
                kind = ev.get("kind", "")
                key = str(ev.get("key", ""))
                x = int(ev.get("x", 0))
                y = int(ev.get("y", 0))
                if kind == "key_down":
                    if win32_input.send_key_down_roblox(key):
                        held_keys.add(key)
                elif kind == "key_up":
                    win32_input.send_key_up_roblox(key)
                    held_keys.discard(key)
                elif kind == "mouse_down":
                    win32_input.send_mouse_down_roblox(key or "left", x if (x or y) else None, y if (x or y) else None)
                    held_btns.add(key or "left")
                elif kind == "mouse_up":
                    win32_input.send_mouse_up_roblox(key or "left", x if (x or y) else None, y if (x or y) else None)
                    held_btns.discard(key or "left")
        finally:
            for k in list(held_keys):
                win32_input.send_key_up_roblox(k)
            for b in list(held_btns):
                win32_input.send_mouse_up_roblox(b)

    def _perform_pulse(self) -> None:
        if self.action == "macro" and self._get_macro and self.macro_name:
            macro = self._get_macro(self.macro_name)
            if macro and macro.events:
                self._run_macro_once(macro)
                return

        if self.action == "move_click":
            dirs = random.sample(["w", "a", "s", "d"], k=random.choice([1, 2]))
            for d in dirs:
                if self._stop.is_set():
                    return
                win32_input.send_key_down_roblox(d)
                self._stop.wait(random.uniform(0.25, 0.50))
                win32_input.send_key_up_roblox(d)
                self._stop.wait(0.05)
            if random.random() < 0.5:
                win32_input.tap_key_roblox("space", 0.05)
                self._stop.wait(0.05)
            win32_input.send_mouse_click_roblox("left")
            return

        if self.action == "nudge":
            win32_input.tap_key_roblox("w", 0.08)
            self._stop.wait(0.06)
            win32_input.tap_key_roblox("s", 0.08)
        else:
            win32_input.tap_key_roblox("space", 0.06)

    def _loop(self) -> None:
        while not self._stop.is_set():
            wait_sec = max(15, int(self.interval_sec))
            if self._stop.wait(wait_sec):
                break
            self._perform_pulse()
