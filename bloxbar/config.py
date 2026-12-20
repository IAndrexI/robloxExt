"""Persistent JSON storage for settings, macros, keybinds, and redeemed codes."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

APP_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = APP_ROOT / "data"
CONFIG_FILE = DATA_DIR / "config.json"


@dataclass
class MacroEvent:
    kind: str  # "key_down", "key_up", "mouse_down", "mouse_up", "mouse_move"
    delay: float  # seconds since previous event
    key: str = ""  # key name (e.g. "w", "space", "left", "right")
    x: int = 0
    y: int = 0


@dataclass
class MacroData:
    name: str
    events: list[dict[str, Any]] = field(default_factory=list)
    loop_count: int = 1  # 0 = infinite until stopped
    speed: float = 1.0
    record_mouse_moves: bool = False
    jitter_min_ms: float = 0.0
    jitter_max_ms: float = 0.0


@dataclass
class KeybindData:
    id: str
    trigger: str  # e.g. "f6", "x", "mouse_x1"
    action_type: str  # "remap_key", "run_macro", "toggle_autoclicker", "toggle_antiafk", "toggle_overlay"
    target: str = ""  # target key or macro name
    enabled: bool = True
    roblox_only: bool = True


@dataclass
class AppSettings:
    dock_to_roblox: bool = True
    opacity: float = 0.95
    auto_search_codes: bool = True
    emergency_stop_key: str = "f8"
    toggle_menu_key: str = "f9"
    autoclick_cps: float = 12.0
    autoclick_interval_ms: float = 80.0  # down to 1.0 ms (1000/sec)
    autoclick_interval_max_ms: float = 120.0
    autoclick_use_range: bool = False
    autoclick_input_type: str = "mouse_left"  # "mouse_left", "mouse_right", "mouse_middle", or keyboard key e.g. "space", "e"
    autoclick_button: str = "left"  # legacy alias
    autoclick_hotkey: str = "f6"
    autoclick_roblox_only: bool = True
    antiafk_enabled: bool = False
    antiafk_interval_sec: int = 120
    antiafk_action: str = "move_click"  # "move_click", "macro", or "jump"
    antiafk_macro_name: str = ""
    antiafk_roblox_only: bool = True
    autotype_press_enter: bool = True
    autotype_delay_ms: int = 35
    overlay_x: int | None = None
    overlay_y: int | None = None
    # Roblox auto-lifecycle & attachment
    only_show_over_roblox: bool = False
    auto_launch_with_roblox: bool = True
    auto_close_with_roblox: bool = True
    # Optional GPU AI Gameplay Agent
    ai_gpu_enabled: bool = False
    ai_backend: str = "hf_vlm"  # "hf_vlm", "pytorch_cuda", "ollama_vlm", "cpu_imitation"
    ai_hf_model: str = "Qwen/Qwen3-VL-8B-Instruct"
    ai_custom_models: list[str] = field(default_factory=list)
    ai_hf_4bit: bool = True
    ai_ollama_model: str = ""
    ai_capture_fps: int = 15
    ai_action_threshold: float = 0.45
    ai_roblox_only: bool = True
    ai_goal_prompt: str = ""


class ConfigStore:
    """Loads and saves BloxBar configuration in a local JSON file."""

    def __init__(self, path: Path = CONFIG_FILE) -> None:
        self.path = path
        self.settings = AppSettings()
        self.macros: dict[str, MacroData] = {}
        self.keybinds: list[KeybindData] = []
        self.used_codes: dict[str, list[str]] = {}  # universe_id/game_key -> list of redeemed codes
        self.load()

    def load(self) -> None:
        if not self.path.exists():
            self._seed_defaults()
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            self._seed_defaults()
            return

        settings_raw = raw.get("settings", {})
        valid_fields = set(AppSettings.__dataclass_fields__.keys())
        filtered = {k: v for k, v in settings_raw.items() if k in valid_fields}
        self.settings = AppSettings(**filtered)

        self.macros = {}
        for name, m in raw.get("macros", {}).items():
            self.macros[name] = MacroData(
                name=m.get("name", name),
                events=m.get("events", []),
                loop_count=int(m.get("loop_count", 1)),
                speed=float(m.get("speed", 1.0)),
                record_mouse_moves=bool(m.get("record_mouse_moves", False)),
                jitter_min_ms=float(m.get("jitter_min_ms", 0.0)),
                jitter_max_ms=float(m.get("jitter_max_ms", 0.0)),
            )

        self.keybinds = []
        for kb in raw.get("keybinds", []):
            self.keybinds.append(
                KeybindData(
                    id=kb.get("id", ""),
                    trigger=kb.get("trigger", ""),
                    action_type=kb.get("action_type", "remap_key"),
                    target=kb.get("target", ""),
                    enabled=bool(kb.get("enabled", True)),
                    roblox_only=bool(kb.get("roblox_only", True)),
                )
            )

        self.used_codes = {
            str(k): list(v) for k, v in raw.get("used_codes", {}).items() if isinstance(v, list)
        }

    def _seed_defaults(self) -> None:
        self.macros = {
            "Quick Jump Loop": MacroData(
                name="Quick Jump Loop",
                events=[
                    {"kind": "key_down", "delay": 0.0, "key": "space", "x": 0, "y": 0},
                    {"kind": "key_up", "delay": 0.08, "key": "space", "x": 0, "y": 0},
                    {"kind": "key_down", "delay": 0.65, "key": "space", "x": 0, "y": 0},
                    {"kind": "key_up", "delay": 0.08, "key": "space", "x": 0, "y": 0},
                ],
                loop_count=0,
                speed=1.0,
            ),
        }
        self.keybinds = []
        self.used_codes = {}
        self.save()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "settings": asdict(self.settings),
            "macros": {name: asdict(m) for name, m in self.macros.items()},
            "keybinds": [asdict(kb) for kb in self.keybinds],
            "used_codes": self.used_codes,
        }
        self.path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def mark_code_used(self, game_key: str, code: str, used: bool = True) -> None:
        codes = set(self.used_codes.get(game_key, []))
        if used:
            codes.add(code)
        else:
            codes.discard(code)
        self.used_codes[game_key] = sorted(codes)
        self.save()

    def is_code_used(self, game_key: str, code: str) -> bool:
        return code in self.used_codes.get(game_key, [])
