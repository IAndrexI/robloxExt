"""Global hotkey & keybind remapper engine with synthetic-input loop protection."""

from __future__ import annotations

import threading
from typing import Any, Callable

from pynput import keyboard, mouse

from .config import ConfigStore, KeybindData
from .macro_engine import pynput_button_to_name, pynput_key_to_name
from . import win32_input


class KeybindEngine:
    """Listens globally for built-in hotkeys and user-defined keybinds/remaps."""

    def __init__(
        self,
        store: ConfigStore,
        on_emergency_stop: Callable[[], None],
        on_toggle_overlay: Callable[[], None],
        on_toggle_autoclicker: Callable[[], None],
        on_toggle_antiafk: Callable[[], None],
        on_run_macro: Callable[[str], None],
    ) -> None:
        self.store = store
        self._on_emergency_stop = on_emergency_stop
        self._on_toggle_overlay = on_toggle_overlay
        self._on_toggle_autoclicker = on_toggle_autoclicker
        self._on_toggle_antiafk = on_toggle_antiafk
        self._on_run_macro = on_run_macro

        self._kb_listener: keyboard.Listener | None = None
        self._mouse_listener: mouse.Listener | None = None
        self._pressed_triggers: set[str] = set()
        self._active_remaps: dict[str, str] = {}  # trigger -> target key currently held down
        self._capture_callback: Callable[[str], None] | None = None
        self._lock = threading.Lock()

    def start(self) -> None:
        if self._kb_listener is not None:
            return

        def _kb_filter(_msg: int, data: Any) -> bool:
            if getattr(data, "dwExtraInfo", 0) == win32_input.SYNTHETIC_EXTRA_INFO:
                return False
            return True

        def _mouse_filter(_msg: int, data: Any) -> bool:
            if getattr(data, "dwExtraInfo", 0) == win32_input.SYNTHETIC_EXTRA_INFO:
                return False
            return True

        self._kb_listener = keyboard.Listener(
            on_press=self._handle_kb_press,
            on_release=self._handle_kb_release,
            win32_event_filter=_kb_filter,
        )
        self._mouse_listener = mouse.Listener(
            on_click=self._handle_mouse_click,
            win32_event_filter=_mouse_filter,
        )
        self._kb_listener.start()
        self._mouse_listener.start()

    def stop(self) -> None:
        if self._kb_listener:
            self._kb_listener.stop()
            self._kb_listener = None
        if self._mouse_listener:
            self._mouse_listener.stop()
            self._mouse_listener = None
        # Ensure no remapped key remains held
        with self._lock:
            for target in list(self._active_remaps.values()):
                win32_input.key_up(target)
            self._active_remaps.clear()
            self._pressed_triggers.clear()

    def start_capture(self, callback: Callable[[str], None]) -> None:
        """Capture the next key or side mouse button press for binding setup."""
        with self._lock:
            self._capture_callback = callback

    def cancel_capture(self) -> None:
        with self._lock:
            self._capture_callback = None

    def _finish_capture(self, token: str) -> bool:
        with self._lock:
            cb = self._capture_callback
            if cb is None:
                return False
            self._capture_callback = None
        try:
            cb(token)
        except Exception:
            pass
        return True

    def _handle_kb_press(self, key: keyboard.Key | keyboard.KeyCode | None) -> None:
        name = pynput_key_to_name(key)
        if not name:
            return
        if self._finish_capture(name):
            return
        self._on_trigger_down(name)

    def _handle_kb_release(self, key: keyboard.Key | keyboard.KeyCode | None) -> None:
        name = pynput_key_to_name(key)
        if not name:
            return
        self._on_trigger_up(name)

    def _handle_mouse_click(self, _x: int, _y: int, button: mouse.Button, pressed: bool) -> None:
        btn = pynput_button_to_name(button)
        token = f"mouse_{btn}"
        if pressed:
            # Allow capturing middle / side mouse buttons (avoid swallowing left/right UI clicks)
            if btn in ("middle", "x1", "x2"):
                if self._finish_capture(token):
                    return
            if btn in ("middle", "x1", "x2"):
                self._on_trigger_down(token)
        else:
            if btn in ("middle", "x1", "x2"):
                self._on_trigger_up(token)

    def _on_trigger_down(self, token: str) -> None:
        with self._lock:
            if token in self._pressed_triggers:
                return
            self._pressed_triggers.add(token)

        settings = self.store.settings
        if token == settings.emergency_stop_key.lower():
            self._on_emergency_stop()
            return
        if token == settings.toggle_menu_key.lower():
            self._on_toggle_overlay()
            return
        if token == settings.autoclick_hotkey.lower():
            self._on_toggle_autoclicker()
            return

        # Check user-defined keybinds
        in_roblox: bool | None = None
        for kb in list(self.store.keybinds):
            if not kb.enabled or kb.trigger.lower() != token:
                continue
            if kb.roblox_only:
                if in_roblox is None:
                    in_roblox = win32_input.is_roblox_foreground()
                if not in_roblox:
                    continue
            self._dispatch_keybind_down(kb, token)

    def _on_trigger_up(self, token: str) -> None:
        with self._lock:
            self._pressed_triggers.discard(token)
            remapped = self._active_remaps.pop(token, None)
        if remapped:
            win32_input.key_up(remapped)

    def _dispatch_keybind_down(self, kb: KeybindData, token: str) -> None:
        if kb.action_type == "remap_key" and kb.target:
            target = win32_input.normalize_key_name(kb.target)
            if win32_input.key_down(target):
                with self._lock:
                    self._active_remaps[token] = target
        elif kb.action_type == "run_macro" and kb.target:
            self._on_run_macro(kb.target)
        elif kb.action_type == "toggle_autoclicker":
            self._on_toggle_autoclicker()
        elif kb.action_type == "toggle_antiafk":
            self._on_toggle_antiafk()
        elif kb.action_type == "toggle_overlay":
            self._on_toggle_overlay()
