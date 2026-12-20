"""Synchronized Roblox screen capture, gameplay demonstration recorder, and outcome analyzer."""

from __future__ import annotations

import base64
import io
import json
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable

import cv2
import mss
import numpy as np
from PIL import Image
from pynput import keyboard, mouse

from .config import DATA_DIR
from .macro_engine import pynput_button_to_name, pynput_key_to_name
from . import win32_input

AI_DEMOS_DIR = DATA_DIR / "ai_demos"
FRAME_W = 128
FRAME_H = 72

# Standard Roblox gameplay action vocabulary (multi-label)
ACTION_VOCAB: list[str] = [
    "w",
    "a",
    "s",
    "d",
    "space",
    "e",
    "f",
    "q",
    "r",
    "shift",
    "1",
    "2",
    "3",
    "4",
    "mouse_left",
    "mouse_right",
]
ACTION_INDEX: dict[str, int] = {name: i for i, name in enumerate(ACTION_VOCAB)}
NUM_ACTIONS = len(ACTION_VOCAB)


@dataclass
class ActionOutcomeStat:
    action: str
    count: int
    avg_visual_delta: float
    avg_hud_delta: float
    impact_score: float


@dataclass
class DemoAnalysis:
    demo_name: str
    game_name: str
    frame_count: int
    duration_sec: float
    fps: float
    active_frame_ratio: float
    top_actions: list[ActionOutcomeStat] = field(default_factory=list)
    goal_summary: str = ""
    vlm_analysis: str = ""
    created_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return {
            "demo_name": self.demo_name,
            "game_name": self.game_name,
            "frame_count": self.frame_count,
            "duration_sec": self.duration_sec,
            "fps": self.fps,
            "active_frame_ratio": self.active_frame_ratio,
            "top_actions": [asdict(a) for a in self.top_actions],
            "goal_summary": self.goal_summary,
            "vlm_analysis": self.vlm_analysis,
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "DemoAnalysis":
        stats = [ActionOutcomeStat(**a) for a in data.get("top_actions", [])]
        return cls(
            demo_name=data.get("demo_name", "Demo"),
            game_name=data.get("game_name", "Unknown Game"),
            frame_count=int(data.get("frame_count", 0)),
            duration_sec=float(data.get("duration_sec", 0.0)),
            fps=float(data.get("fps", 4.0)),
            active_frame_ratio=float(data.get("active_frame_ratio", 0.0)),
            top_actions=stats,
            goal_summary=data.get("goal_summary", ""),
            vlm_analysis=data.get("vlm_analysis", ""),
            created_at=float(data.get("created_at", 0.0)),
        )


def capture_roblox_frame(
    sct: mss.mss,
    size: tuple[int, int] = (FRAME_W, FRAME_H),
    return_pil: bool = False,
) -> tuple[np.ndarray, win32_input.WindowRect | None, Image.Image | None]:
    """Capture the Roblox Player window (or primary monitor fallback) as an RGB array."""
    win = win32_input.find_roblox_window()
    if win and win.width >= 100 and win.height >= 100:
        region = {
            "left": max(0, win.left),
            "top": max(0, win.top),
            "width": win.width,
            "height": win.height,
        }
    else:
        mon = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
        region = {
            "left": mon["left"],
            "top": mon["top"],
            "width": mon["width"],
            "height": mon["height"],
        }

    raw = sct.grab(region)
    # Fast BGRA -> RGB + cv2.resize so 30 FPS recording has minimal CPU overhead
    bgra = np.asarray(raw, dtype=np.uint8)
    rgb = cv2.cvtColor(bgra, cv2.COLOR_BGRA2RGB)
    arr = cv2.resize(rgb, size, interpolation=cv2.INTER_LINEAR)
    if return_pil:
        kf_rgb = cv2.resize(rgb, (768, 432), interpolation=cv2.INTER_LINEAR)
        keyframe = Image.fromarray(kf_rgb)
        return arr, win, keyframe
    return arr, win, None


def encode_image_b64(img: Image.Image, quality: int = 75) -> str:
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def compute_frame_deltas(prev_frame: np.ndarray, curr_frame: np.ndarray) -> tuple[float, float]:
    """Compute overall visual change and HUD-region change (top/bottom/edges) between frames."""
    diff = np.abs(curr_frame.astype(np.float32) - prev_frame.astype(np.float32)) / 255.0
    overall = float(diff.mean())
    # HUD counters, currency bars, XP bars, and popup banners typically live in top 22% & bottom 22%
    h = curr_frame.shape[0]
    band = max(4, int(h * 0.22))
    hud_top = diff[:band, :, :].mean()
    hud_bot = diff[h - band :, :, :].mean()
    hud = float((hud_top + hud_bot) * 0.5)
    return overall, hud


def analyze_demonstration(
    demo_name: str,
    game_name: str,
    frames: np.ndarray,
    actions: np.ndarray,
    fps: float,
) -> tuple[DemoAnalysis, np.ndarray, np.ndarray]:
    """Analyze recorded gameplay: map key interactions -> visual/HUD outcomes & sample weights."""
    n = len(frames)
    if n == 0:
        return (
            DemoAnalysis(demo_name, game_name, 0, 0.0, fps, 0.0, [], "No frames recorded."),
            np.zeros((0,), dtype=np.float32),
            np.zeros((0,), dtype=np.float32),
        )

    visual_deltas = np.zeros((n,), dtype=np.float32)
    hud_deltas = np.zeros((n,), dtype=np.float32)
    for i in range(1, n):
        v, h = compute_frame_deltas(frames[i - 1], frames[i])
        visual_deltas[i] = v
        hud_deltas[i] = h

    # Future outcome signal: average visual + 2x HUD response over the next ~1 second
    horizon = max(2, int(round(fps * 1.0)))
    future_outcome = np.zeros((n,), dtype=np.float32)
    for i in range(n):
        end = min(n, i + 1 + horizon)
        if end > i + 1:
            future_outcome[i] = float(
                visual_deltas[i + 1 : end].mean() + 2.0 * hud_deltas[i + 1 : end].mean()
            )

    baseline_v = float(visual_deltas.mean()) + 1e-5
    baseline_h = float(hud_deltas.mean()) + 1e-5

    stats: list[ActionOutcomeStat] = []
    for idx, act_name in enumerate(ACTION_VOCAB):
        mask = actions[:, idx] > 0.5
        count = int(mask.sum())
        if count == 0:
            continue
        # Measure visual & HUD delta shortly after frames where this key was pressed
        post_v: list[float] = []
        post_h: list[float] = []
        for t in np.where(mask)[0]:
            end = min(n, int(t) + 1 + horizon)
            if end > t + 1:
                post_v.append(float(visual_deltas[t + 1 : end].mean()))
                post_h.append(float(hud_deltas[t + 1 : end].mean()))
        avg_v = float(np.mean(post_v)) if post_v else 0.0
        avg_h = float(np.mean(post_h)) if post_h else 0.0
        impact = (avg_h / baseline_h) * 0.65 + (avg_v / baseline_v) * 0.35
        stats.append(
            ActionOutcomeStat(
                action=act_name,
                count=count,
                avg_visual_delta=round(avg_v, 4),
                avg_hud_delta=round(avg_h, 4),
                impact_score=round(impact, 2),
            )
        )

    stats.sort(key=lambda s: (s.impact_score * min(s.count, 25), s.count), reverse=True)

    # Outcome-weighted sample weights for training (prioritize active & high-outcome transitions)
    p75 = float(np.percentile(future_outcome, 75)) if n > 4 else float(future_outcome.mean())
    weights = np.ones((n,), dtype=np.float32)
    has_action = actions.sum(axis=1) > 0.5
    weights[has_action] += 0.6
    if p75 > 1e-5:
        weights += np.clip(future_outcome / p75, 0.0, 1.5)

    # Normalized goal value target in [0, 1]
    max_out = float(np.percentile(future_outcome, 95)) + 1e-6 if n > 4 else 1.0
    goal_targets = np.clip(future_outcome / max_out, 0.0, 1.0).astype(np.float32)

    active_ratio = float(has_action.mean())
    duration = round(n / max(fps, 1.0), 1)

    if stats:
        top_desc = ", ".join(
            f"{s.action.upper()} ({s.count}x, {s.impact_score:.1f}x impact)" for s in stats[:4]
        )
        goal_summary = (
            f"Analyzed {duration}s of {game_name} ({n} frames). "
            f"Key interactions driving visual/HUD outcomes: {top_desc}."
        )
    else:
        goal_summary = f"Recorded {duration}s ({n} frames) of {game_name}, but few tracked key interactions were detected."

    analysis = DemoAnalysis(
        demo_name=demo_name,
        game_name=game_name,
        frame_count=n,
        duration_sec=duration,
        fps=fps,
        active_frame_ratio=round(active_ratio, 3),
        top_actions=stats,
        goal_summary=goal_summary,
    )
    return analysis, weights, goal_targets


def save_demonstration(
    demo_name: str,
    frames: np.ndarray,
    actions: np.ndarray,
    clicks: np.ndarray,
    has_click: np.ndarray,
    weights: np.ndarray,
    goal_targets: np.ndarray,
    analysis: DemoAnalysis,
    keyframes_b64: list[str] | None = None,
    keyframe_notes: list[str] | None = None,
) -> Path:
    AI_DEMOS_DIR.mkdir(parents=True, exist_ok=True)
    safe = "".join(c if (c.isalnum() or c in "-_ ") else "_" for c in demo_name).strip() or "demo"
    npz_path = AI_DEMOS_DIR / f"{safe}.npz"
    meta_path = AI_DEMOS_DIR / f"{safe}.json"

    np.savez_compressed(
        npz_path,
        frames=frames.astype(np.uint8),
        actions=actions.astype(np.float32),
        clicks=clicks.astype(np.float32),
        has_click=has_click.astype(np.uint8),
        weights=weights.astype(np.float32),
        goal_targets=goal_targets.astype(np.float32),
    )
    meta = analysis.to_dict()
    meta["file_stem"] = safe
    if keyframes_b64:
        meta["keyframes_b64"] = keyframes_b64[:6]
    if keyframe_notes:
        meta["keyframe_notes"] = keyframe_notes[:6]
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return npz_path


def update_demo_vlm_analysis(file_stem: str, vlm_text: str) -> None:
    meta_path = AI_DEMOS_DIR / f"{file_stem}.json"
    if not meta_path.exists():
        return
    try:
        raw = json.loads(meta_path.read_text(encoding="utf-8"))
        raw["vlm_analysis"] = vlm_text
        meta_path.write_text(json.dumps(raw, indent=2), encoding="utf-8")
    except Exception:
        pass


def list_demonstrations() -> list[tuple[str, DemoAnalysis]]:
    if not AI_DEMOS_DIR.exists():
        return []
    out: list[tuple[str, DemoAnalysis]] = []
    for meta_path in sorted(AI_DEMOS_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            raw = json.loads(meta_path.read_text(encoding="utf-8"))
            out.append((meta_path.stem, DemoAnalysis.from_dict(raw)))
        except Exception:
            continue
    return out


def load_demonstration(file_stem: str) -> tuple[dict[str, np.ndarray], DemoAnalysis, list[str]]:
    npz_path = AI_DEMOS_DIR / f"{file_stem}.npz"
    meta_path = AI_DEMOS_DIR / f"{file_stem}.json"
    data = dict(np.load(npz_path))
    raw_meta = json.loads(meta_path.read_text(encoding="utf-8"))
    analysis = DemoAnalysis.from_dict(raw_meta)
    keyframes = list(raw_meta.get("keyframes_b64", []))
    return data, analysis, keyframes


def load_demo_keyframe_notes(file_stem: str) -> list[str]:
    meta_path = AI_DEMOS_DIR / f"{file_stem}.json"
    if not meta_path.exists():
        return []
    try:
        raw = json.loads(meta_path.read_text(encoding="utf-8"))
        return list(raw.get("keyframe_notes", []))
    except Exception:
        return []


def delete_demonstration(file_stem: str) -> None:
    for ext in (".npz", ".json"):
        p = AI_DEMOS_DIR / f"{file_stem}{ext}"
        if p.exists():
            p.unlink()


class GameplayRecorder:
    """Watches your live Roblox gameplay (frames + keys + clicks) to learn your method."""

    def __init__(
        self,
        on_progress: Callable[[int, float], None] | None = None,
        on_finished: Callable[[str, DemoAnalysis], None] | None = None,
        on_observation: Callable[[str], None] | None = None,
    ) -> None:
        self._on_progress = on_progress
        self._on_finished = on_finished
        self._on_observation = on_observation
        self._recording = False
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

        self._held_keys: set[str] = set()
        self._pulse_keys: set[str] = set()  # captures quick taps between frames
        self._last_click_xy: tuple[float, float] = (0.5, 0.5)
        self._clicked_since_last: bool = False
        self._lock = threading.Lock()

        self._kb_listener: keyboard.Listener | None = None
        self._mouse_listener: mouse.Listener | None = None

        self._demo_name: str = ""
        self._game_name: str = ""
        self._fps: int = 4
        self._roblox_only: bool = True

    @property
    def is_recording(self) -> bool:
        return self._recording

    def start(
        self,
        demo_name: str,
        game_name: str = "Roblox Game",
        fps: int = 4,
        roblox_only: bool = True,
    ) -> None:
        if self._recording:
            return
        self._demo_name = demo_name.strip() or f"{game_name} Demo"
        self._game_name = game_name or "Roblox Game"
        self._fps = max(1, min(30, int(fps)))
        self._roblox_only = roblox_only

        with self._lock:
            self._held_keys.clear()
            self._pulse_keys.clear()
            self._clicked_since_last = False

        self._recording = True
        self._stop_event.clear()

        def _filter(_msg: int, data: Any) -> bool:
            return getattr(data, "dwExtraInfo", 0) != win32_input.SYNTHETIC_EXTRA_INFO

        self._kb_listener = keyboard.Listener(
            on_press=self._on_kb_press,
            on_release=self._on_kb_release,
            win32_event_filter=_filter,
        )
        self._mouse_listener = mouse.Listener(
            on_click=self._on_mouse_click,
            win32_event_filter=_filter,
        )
        self._kb_listener.start()
        self._mouse_listener.start()

        self._thread = threading.Thread(target=self._capture_loop, name="GameplayRecorder", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if not self._recording:
            return
        self._recording = False
        self._stop_event.set()
        if self._kb_listener:
            self._kb_listener.stop()
            self._kb_listener = None
        if self._mouse_listener:
            self._mouse_listener.stop()
            self._mouse_listener = None

    def _norm_action(self, key_name: str | None) -> str | None:
        if not key_name:
            return None
        if key_name in ("shift_l", "shift_r", "shift"):
            return "shift"
        return key_name if key_name in ACTION_INDEX else None

    def _on_kb_press(self, key: keyboard.Key | keyboard.KeyCode | None) -> None:
        act = self._norm_action(pynput_key_to_name(key))
        if not act:
            return
        with self._lock:
            self._held_keys.add(act)
            self._pulse_keys.add(act)

    def _on_kb_release(self, key: keyboard.Key | keyboard.KeyCode | None) -> None:
        act = self._norm_action(pynput_key_to_name(key))
        if not act:
            return
        with self._lock:
            self._held_keys.discard(act)

    def _on_mouse_click(self, x: int, y: int, button: mouse.Button, pressed: bool) -> None:
        b = pynput_button_to_name(button)
        act = f"mouse_{b}"
        if act not in ACTION_INDEX:
            return
        win = win32_input.find_roblox_window()
        nx, ny = 0.5, 0.5
        if win and win.width > 0 and win.height > 0:
            nx = max(0.0, min(1.0, (x - win.left) / float(win.width)))
            ny = max(0.0, min(1.0, (y - win.top) / float(win.height)))
        with self._lock:
            if pressed:
                self._held_keys.add(act)
                self._pulse_keys.add(act)
                self._last_click_xy = (nx, ny)
                self._clicked_since_last = True
            else:
                self._held_keys.discard(act)

    def _capture_loop(self) -> None:
        frames_list: list[np.ndarray] = []
        actions_list: list[np.ndarray] = []
        clicks_list: list[tuple[float, float]] = []
        has_click_list: list[int] = []
        keyframes_b64: list[str] = []
        keyframe_notes: list[str] = []

        interval = 1.0 / float(self._fps)
        t_start = time.perf_counter()
        last_obs_ts = 0.0
        prev_frame: np.ndarray | None = None

        with mss.mss() as sct:
            while not self._stop_event.is_set():
                loop_t0 = time.perf_counter()
                if self._roblox_only and not win32_input.is_roblox_foreground():
                    self._stop_event.wait(0.15)
                    continue

                want_keyframe = len(frames_list) % max(1, self._fps * 3) == 0 and len(keyframes_b64) < 6
                try:
                    frame, _win, pil_kf = capture_roblox_frame(sct, return_pil=want_keyframe)
                except Exception:
                    self._stop_event.wait(interval)
                    continue

                vec = np.zeros((NUM_ACTIONS,), dtype=np.float32)
                with self._lock:
                    active = self._held_keys | self._pulse_keys
                    self._pulse_keys.clear()
                    cxy = self._last_click_xy
                    clicked = 1 if self._clicked_since_last else 0
                    self._clicked_since_last = False

                for act in active:
                    idx = ACTION_INDEX.get(act)
                    if idx is not None:
                        vec[idx] = 1.0

                vis_d, hud_d = (0.0, 0.0)
                if prev_frame is not None:
                    vis_d, hud_d = compute_frame_deltas(prev_frame, frame)
                prev_frame = frame

                now_obs = time.perf_counter()
                if self._on_observation and (now_obs - last_obs_ts >= 1.5 or pil_kf is not None):
                    last_obs_ts = now_obs
                    act_list = sorted(active) if active else ["observing"]
                    eff_fps = len(frames_list) / max(0.2, now_obs - t_start)
                    msg = (
                        f"[t={now_obs - t_start:.1f}s | {eff_fps:.1f} FPS] "
                        f"Inputs: {', '.join(act_list)} | "
                        f"Motion: {vis_d * 100:.1f}% | HUD Δ: {hud_d * 100:.1f}%"
                    )
                    try:
                        self._on_observation(msg)
                    except Exception:
                        pass
                    if pil_kf is not None:
                        self._emit_ocr_observation(pil_kf)

                if pil_kf is not None:
                    keyframes_b64.append(encode_image_b64(pil_kf, quality=78))
                    elapsed_now = round(time.perf_counter() - t_start, 1)
                    act_list = sorted(active) if active else ["idle"]
                    click_note = f", clicked ({cxy[0]:.2f}, {cxy[1]:.2f})" if clicked else ""
                    keyframe_notes.append(
                        f"Frame {len(keyframes_b64)} (t={elapsed_now}s): inputs={act_list}{click_note}"
                    )

                frames_list.append(frame)
                actions_list.append(vec)
                clicks_list.append(cxy)
                has_click_list.append(clicked)

                if self._on_progress:
                    try:
                        self._on_progress(len(frames_list), time.perf_counter() - t_start)
                    except Exception:
                        pass

                # Cap single demo at 3600 frames (~2 min at 30 FPS) to keep RAM/VRAM lean
                if len(frames_list) >= 3600:
                    self._stop_event.set()
                    break

                elapsed = time.perf_counter() - loop_t0
                if elapsed < interval:
                    self._stop_event.wait(interval - elapsed)

        self._recording = False
        if not frames_list:
            if self._on_finished:
                empty = DemoAnalysis(self._demo_name, self._game_name, 0, 0.0, self._fps, 0.0)
                self._on_finished("", empty)
            return

        frames_arr = np.stack(frames_list, axis=0)
        actions_arr = np.stack(actions_list, axis=0)
        clicks_arr = np.asarray(clicks_list, dtype=np.float32)
        has_click_arr = np.asarray(has_click_list, dtype=np.uint8)

        analysis, weights, goal_targets = analyze_demonstration(
            self._demo_name, self._game_name, frames_arr, actions_arr, float(self._fps)
        )
        saved_path = save_demonstration(
            self._demo_name,
            frames_arr,
            actions_arr,
            clicks_arr,
            has_click_arr,
            weights,
            goal_targets,
            analysis,
            keyframes_b64=keyframes_b64,
            keyframe_notes=keyframe_notes,
        )
        if self._on_finished:
            try:
                self._on_finished(saved_path.stem, analysis)
            except Exception:
                pass

    def _emit_ocr_observation(self, pil_kf: Image.Image) -> None:
        """Read visible Roblox UI text in a background thread so recording never drops FPS."""
        if not self._on_observation:
            return

        def _ocr_worker() -> None:
            try:
                from .code_autofill import CodeAutoFiller

                if not hasattr(self, "_obs_ocr"):
                    self._obs_ocr = CodeAutoFiller()
                bgr = cv2.cvtColor(np.asarray(pil_kf, dtype=np.uint8), cv2.COLOR_RGB2BGR)
                boxes = self._obs_ocr._run_ocr(bgr)
                texts = [b.text for b in boxes if b.score >= 0.55 and b.cy > 40][:5]
                if texts and self._on_observation:
                    self._on_observation(f"AI sees UI text: {texts}")
            except Exception:
                pass

        threading.Thread(target=_ocr_worker, name="RecObsOCR", daemon=True).start()
