"""Optional GPU-accelerated Gameplay AI: CUDA Behavioral Cloning + Ollama VLM Goal-Seeker."""

from __future__ import annotations

import json
import random
import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import mss
import numpy as np
import requests

from .ai_recorder import (
    ACTION_INDEX,
    ACTION_VOCAB,
    DemoAnalysis,
    FRAME_H,
    FRAME_W,
    NUM_ACTIONS,
    capture_roblox_frame,
    compute_frame_deltas,
    encode_image_b64,
    load_demo_keyframe_notes,
    load_demonstration,
    update_demo_vlm_analysis,
)
from .config import DATA_DIR
from .hf_vlm import SHARED_HF_VLM, is_hf_stack_available
from . import win32_input

AI_MODELS_DIR = DATA_DIR / "ai_models"
OLLAMA_URL = "http://localhost:11434"
VISION_MODEL_HINTS = ("vision", "llava", "vl", "minicpm-v", "moondream", "gemma3", "pixtral", "bakllava")


@dataclass
class AICapabilities:
    torch_installed: bool = False
    cuda_available: bool = False
    hf_vlm_available: bool = False
    bitsandbytes_available: bool = False
    gpu_name: str = ""
    vram_gb: float = 0.0
    ollama_running: bool = False
    ollama_models: list[str] = None  # type: ignore[assignment]
    ollama_vision_models: list[str] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.ollama_models is None:
            self.ollama_models = []
        if self.ollama_vision_models is None:
            self.ollama_vision_models = []


def detect_ai_capabilities() -> AICapabilities:
    """Detect local CUDA GPU, PyTorch availability, and running Ollama models."""
    caps = AICapabilities()
    try:
        import torch  # type: ignore

        caps.torch_installed = True
        if torch.cuda.is_available():
            caps.cuda_available = True
            caps.gpu_name = torch.cuda.get_device_name(0)
            props = torch.cuda.get_device_properties(0)
            caps.vram_gb = round(props.total_memory / (1024**3), 1)
    except Exception:
        pass

    has_tf, has_bnb = is_hf_stack_available()
    caps.hf_vlm_available = caps.torch_installed and has_tf
    caps.bitsandbytes_available = has_bnb

    try:
        r = requests.get(f"{OLLAMA_URL}/api/tags", timeout=1.5)
        if r.ok:
            caps.ollama_running = True
            models = [m.get("name", "") for m in r.json().get("models", []) if m.get("name")]
            caps.ollama_models = models
            caps.ollama_vision_models = [
                m for m in models if any(h in m.lower() for h in VISION_MODEL_HINTS)
            ]
    except Exception:
        pass

    return caps


def _build_6ch_inputs(frames: np.ndarray) -> np.ndarray:
    """Convert (N, H, W, 3) uint8 frames into (N, 6, H, W) float32 [RGB + frame_diff]."""
    f = frames.astype(np.float32) / 255.0
    diffs = np.zeros_like(f)
    if len(f) > 1:
        diffs[1:] = np.abs(f[1:] - f[:-1])
    stacked = np.concatenate([f, diffs], axis=-1)  # (N, H, W, 6)
    return np.transpose(stacked, (0, 3, 1, 2)).copy()


def _create_torch_policy_net() -> Any:
    import torch
    import torch.nn as nn

    class GameplayPolicyNet(nn.Module):
        """Compact GPU CNN predicting actions, click coordinates, and goal-progress value."""

        def __init__(self, num_actions: int = NUM_ACTIONS) -> None:
            super().__init__()
            self.encoder = nn.Sequential(
                nn.Conv2d(6, 24, kernel_size=5, stride=2, padding=2),
                nn.BatchNorm2d(24),
                nn.SiLU(inplace=True),
                nn.Conv2d(24, 48, kernel_size=3, stride=2, padding=1),
                nn.BatchNorm2d(48),
                nn.SiLU(inplace=True),
                nn.Conv2d(48, 96, kernel_size=3, stride=2, padding=1),
                nn.BatchNorm2d(96),
                nn.SiLU(inplace=True),
                nn.Conv2d(96, 128, kernel_size=3, stride=2, padding=1),
                nn.BatchNorm2d(128),
                nn.SiLU(inplace=True),
                nn.AdaptiveAvgPool2d((1, 1)),
                nn.Flatten(),
            )
            self.head = nn.Sequential(
                nn.Linear(128, 128),
                nn.SiLU(inplace=True),
                nn.Dropout(0.15),
            )
            self.action_head = nn.Linear(128, num_actions)
            self.click_head = nn.Linear(128, 2)
            self.value_head = nn.Linear(128, 1)

        def forward(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
            feat = self.head(self.encoder(x))
            action_logits = self.action_head(feat)
            click_xy = torch.sigmoid(self.click_head(feat))
            goal_val = torch.sigmoid(self.value_head(feat)).squeeze(-1)
            return action_logits, click_xy, goal_val

    return GameplayPolicyNet()


def train_policy_on_demo(
    file_stem: str,
    use_gpu: bool = True,
    epochs: int = 35,
    on_progress: Callable[[int, int, float, str], None] | None = None,
) -> tuple[Path, str]:
    """Train an outcome-weighted GameplayPolicyNet on CUDA GPU (or CPU fallback)."""
    import torch
    import torch.nn as nn

    data, _analysis, _kf = load_demonstration(file_stem)
    frames = data["frames"]
    actions = data["actions"]
    clicks = data["clicks"]
    has_click = data["has_click"].astype(np.float32)
    weights = data["weights"]
    goal_targets = data["goal_targets"]

    if len(frames) < 4:
        raise ValueError("Need at least 4 recorded frames to train an AI policy.")

    device = torch.device("cuda" if (use_gpu and torch.cuda.is_available()) else "cpu")
    device_label = torch.cuda.get_device_name(0) if device.type == "cuda" else "CPU"

    x_np = _build_6ch_inputs(frames)
    x_t = torch.from_numpy(x_np).to(device)
    y_act = torch.from_numpy(actions).to(device)
    y_clk = torch.from_numpy(clicks).to(device)
    m_clk = torch.from_numpy(has_click).to(device)
    w_t = torch.from_numpy(weights).to(device)
    y_val = torch.from_numpy(goal_targets).to(device)

    # Positive class weighting so infrequent high-value keys (E, Space, etc.) are learned accurately
    pos_counts = y_act.sum(dim=0).clamp(min=1.0)
    neg_counts = (len(frames) - y_act.sum(dim=0)).clamp(min=1.0)
    pos_weight = (neg_counts / pos_counts).clamp(min=1.0, max=8.0)

    model = _create_torch_policy_net().to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=2.5e-3, weight_decay=1e-4)
    bce = nn.BCEWithLogitsLoss(pos_weight=pos_weight, reduction="none")
    smooth_l1 = nn.SmoothL1Loss(reduction="none")
    mse = nn.MSELoss()

    batch_size = min(32, max(4, len(frames) // 2))
    n = len(frames)
    final_loss = 0.0

    model.train()
    for ep in range(1, epochs + 1):
        perm = torch.randperm(n, device=device)
        ep_loss = 0.0
        steps = 0
        for start in range(0, n, batch_size):
            idx = perm[start : start + batch_size]
            bx = x_t[idx]
            # Mild brightness jitter augmentation for generalization across lighting/camera shifts
            if n >= 8:
                jitter = 1.0 + (torch.rand((len(idx), 1, 1, 1), device=device) - 0.5) * 0.14
                bx = bx.clone()
                bx[:, :3] = (bx[:, :3] * jitter).clamp(0.0, 1.0)

            logits, pred_clk, pred_val = model(bx)
            act_loss = (bce(logits, y_act[idx]).mean(dim=1) * w_t[idx]).mean()
            val_loss = mse(pred_val, y_val[idx])

            clk_mask = m_clk[idx]
            if clk_mask.sum() > 0:
                clk_loss = (smooth_l1(pred_clk, y_clk[idx]).mean(dim=1) * clk_mask).sum() / clk_mask.sum()
            else:
                clk_loss = torch.tensor(0.0, device=device)

            loss = act_loss + 0.5 * clk_loss + 0.35 * val_loss
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()

            ep_loss += float(loss.item())
            steps += 1

        final_loss = ep_loss / max(1, steps)
        if on_progress and (ep == 1 or ep % 5 == 0 or ep == epochs):
            on_progress(ep, epochs, final_loss, device_label)

    AI_MODELS_DIR.mkdir(parents=True, exist_ok=True)
    ckpt_path = AI_MODELS_DIR / f"{file_stem}.pt"
    torch.save(
        {
            "state_dict": {k: v.cpu() for k, v in model.state_dict().items()},
            "vocab": ACTION_VOCAB,
            "frame_w": FRAME_W,
            "frame_h": FRAME_H,
            "trained_on": device_label,
            "final_loss": final_loss,
        },
        ckpt_path,
    )
    return ckpt_path, f"Trained {epochs} epochs on {device_label} (loss {final_loss:.3f})"


def has_trained_model(file_stem: str) -> bool:
    return (AI_MODELS_DIR / f"{file_stem}.pt").exists()


def analyze_demo_with_hf_vlm(
    file_stem: str,
    model_id: str = "Qwen/Qwen3-VL-8B-Instruct",
    use_gpu: bool = True,
    use_4bit: bool = True,
    goal_hint: str = "",
    on_status: Callable[[str], None] | None = None,
) -> str:
    """Use Hugging Face Qwen3-VL on GPU to deeply read and explain the player's gameplay method."""
    _data, analysis, keyframes = load_demonstration(file_stem)
    notes = load_demo_keyframe_notes(file_stem)
    top_keys = ", ".join(f"{s.action.upper()} ({s.count}x)" for s in analysis.top_actions[:8]) or "none"

    result = SHARED_HF_VLM.understand_gameplay_demo(
        game_name=analysis.game_name,
        keyframes_b64=keyframes,
        timeline_notes=notes,
        top_keys_summary=top_keys,
        goal_hint=goal_hint,
        model_id=model_id,
        use_gpu=use_gpu,
        use_4bit=use_4bit,
        on_status=on_status,
    )
    summary = result.get("summary", "").strip()
    if summary:
        update_demo_vlm_analysis(file_stem, summary)
    return summary


def analyze_demo_with_ollama_vlm(
    file_stem: str,
    model_name: str,
    goal_hint: str = "",
) -> str:
    """Use a local GPU Ollama Vision model to explain the player's gameplay method & goal."""
    _data, analysis, keyframes = load_demonstration(file_stem)
    if not keyframes:
        return "No keyframes saved in this demo for vision analysis."

    top_keys = ", ".join(f"{s.action.upper()} ({s.count}x)" for s in analysis.top_actions[:6]) or "none"
    prompt = (
        f"You are analyzing a Roblox gameplay demonstration from '{analysis.game_name}'. "
        f"During this {analysis.duration_sec}s clip, the player most frequently used these inputs: {top_keys}. "
        f"{('Player goal note: ' + goal_hint + ' ') if goal_hint else ''}"
        "In 3 concise bullet points, explain: (1) what activity/objective the player is doing, "
        "(2) how their key/click interactions work, and (3) what reward/goal they are achieving."
    )
    try:
        r = requests.post(
            f"{OLLAMA_URL}/api/chat",
            json={
                "model": model_name,
                "stream": False,
                "messages": [
                    {
                        "role": "user",
                        "content": prompt,
                        "images": keyframes[:2],
                    }
                ],
            },
            timeout=45,
        )
        if r.ok:
            return r.json().get("message", {}).get("content", "").strip()
        return f"Ollama returned HTTP {r.status_code}."
    except Exception as exc:
        return f"Ollama vision request failed: {exc}"


class NumpyVisualPolicy:
    """Zero-dependency fallback visual imitation policy using outcome-weighted cosine retrieval."""

    def __init__(self, file_stem: str) -> None:
        data, _analysis, _kf = load_demonstration(file_stem)
        frames = data["frames"]
        self.actions = data["actions"]
        self.clicks = data["clicks"]
        self.weights = data["weights"]
        self.goal_targets = data["goal_targets"]
        # Downsample further to 32x18 RGB+diff for instant CPU retrieval
        small = frames[:, ::4, ::4, :].astype(np.float32) / 255.0
        diffs = np.zeros_like(small)
        if len(small) > 1:
            diffs[1:] = np.abs(small[1:] - small[:-1])
        feats = np.concatenate([small, diffs], axis=-1).reshape(len(frames), -1)
        norms = np.linalg.norm(feats, axis=1, keepdims=True) + 1e-6
        self.feats = feats / norms

    def predict(self, curr_frame: np.ndarray, prev_frame: np.ndarray) -> tuple[np.ndarray, tuple[float, float], float]:
        s_curr = curr_frame[::4, ::4, :].astype(np.float32) / 255.0
        s_prev = prev_frame[::4, ::4, :].astype(np.float32) / 255.0
        vec = np.concatenate([s_curr, np.abs(s_curr - s_prev)], axis=-1).reshape(-1)
        vec = vec / (np.linalg.norm(vec) + 1e-6)
        sims = self.feats @ vec
        k = min(5, len(sims))
        top_idx = np.argpartition(sims, -k)[-k:]
        top_w = np.clip(sims[top_idx], 0.0, 1.0) * self.weights[top_idx]
        w_sum = float(top_w.sum()) + 1e-6
        probs = (self.actions[top_idx] * top_w[:, None]).sum(axis=0) / w_sum
        click = (self.clicks[top_idx] * top_w[:, None]).sum(axis=0) / w_sum
        val = float((self.goal_targets[top_idx] * top_w).sum() / w_sum)
        return probs, (float(click[0]), float(click[1])), val


class GameplayAIAgent:
    """Runs the learned gameplay policy live to achieve the demonstrated goal inside Roblox."""

    def __init__(
        self,
        on_status: Callable[[str], None] | None = None,
        on_state_changed: Callable[[bool], None] | None = None,
    ) -> None:
        self._on_status = on_status
        self._on_state_changed = on_state_changed
        self._running = False
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._held_keys: set[str] = set()
        self._held_mouse: set[str] = set()

    @property
    def is_running(self) -> bool:
        return self._running

    def _emit_status(self, text: str) -> None:
        if self._on_status:
            try:
                self._on_status(text)
            except Exception:
                pass

    def start(
        self,
        file_stem: str,
        use_gpu: bool = True,
        backend: str = "hf_vlm",
        hf_model: str = "Qwen/Qwen3-VL-8B-Instruct",
        hf_4bit: bool = True,
        ollama_model: str = "",
        fps: int = 5,
        threshold: float = 0.45,
        roblox_only: bool = True,
        goal_prompt: str = "",
    ) -> None:
        if self._running:
            return
        self._running = True
        self._stop_event.clear()
        if self._on_state_changed:
            self._on_state_changed(True)

        self._thread = threading.Thread(
            target=self._run_loop,
            args=(
                file_stem,
                use_gpu,
                backend,
                hf_model,
                hf_4bit,
                ollama_model,
                fps,
                threshold,
                roblox_only,
                goal_prompt,
            ),
            name="GameplayAIAgent",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        if not self._running:
            return
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._release_all_inputs()
        self._running = False
        if self._on_state_changed:
            self._on_state_changed(False)
        self._emit_status("AI Agent stopped.")

    def _release_all_inputs(self) -> None:
        for k in list(self._held_keys):
            win32_input.send_key_up_roblox(k)
        self._held_keys.clear()
        for b in list(self._held_mouse):
            win32_input.send_mouse_up_roblox(b)
        self._held_mouse.clear()

    def _apply_predicted_actions(
        self,
        probs: np.ndarray,
        click_xy: tuple[float, float],
        threshold: float,
        win: win32_input.WindowRect | None,
    ) -> list[str]:
        desired_keys: set[str] = set()
        desired_clicks: list[str] = []

        for idx, act in enumerate(ACTION_VOCAB):
            if float(probs[idx]) >= threshold:
                if act == "mouse_left":
                    desired_clicks.append("left")
                elif act == "mouse_right":
                    desired_clicks.append("right")
                else:
                    desired_keys.add(act)

        # Release keys no longer predicted
        for k in list(self._held_keys - desired_keys):
            win32_input.send_key_up_roblox(k)
            self._held_keys.discard(k)

        # Press newly predicted keys (strictly inside Roblox)
        for k in desired_keys - self._held_keys:
            if win32_input.send_key_down_roblox(k):
                self._held_keys.add(k)

        # Execute predicted clicks relative to current Roblox window bounds
        if desired_clicks:
            cx, cy = None, None
            if win and win.width > 0 and win.height > 0:
                cx = int(win.left + max(0.02, min(0.98, click_xy[0])) * win.width)
                cy = int(win.top + max(0.06, min(0.96, click_xy[1])) * win.height)
            for btn in desired_clicks:
                win32_input.send_mouse_click_roblox(btn, cx, cy)

        return sorted(desired_keys) + [f"click_{b}" for b in desired_clicks]

    def _run_ollama_vlm_loop(
        self,
        analysis: DemoAnalysis,
        model_name: str,
        roblox_only: bool,
        goal_prompt: str,
    ) -> None:
        goal = goal_prompt.strip() or analysis.vlm_analysis or analysis.goal_summary
        top_keys = ", ".join(s.action for s in analysis.top_actions[:8]) or "w, a, s, d, space, e, mouse_left"
        self._emit_status(f"Running Ollama GPU VLM ({model_name})...")

        with mss.mss() as sct:
            while not self._stop_event.is_set():
                if roblox_only and not win32_input.is_roblox_foreground():
                    self._release_all_inputs()
                    self._emit_status("Paused — focus Roblox window to resume AI Agent")
                    self._stop_event.wait(0.3)
                    continue

                _arr, win, pil_img = capture_roblox_frame(sct, return_pil=True)
                if pil_img is None:
                    self._stop_event.wait(0.5)
                    continue

                b64 = encode_image_b64(pil_img, quality=70)
                prompt = (
                    f"Game: {analysis.game_name}. Goal: {goal}. "
                    f"Allowed keys: [{top_keys}]. "
                    "Look at the screenshot and choose the next short action to progress toward the goal. "
                    'Respond ONLY with JSON: {"keys": ["w"], "hold_ms": 350, "click": [0.5, 0.5] or null, "reason": "short"}'
                )
                try:
                    r = requests.post(
                        f"{OLLAMA_URL}/api/chat",
                        json={
                            "model": model_name,
                            "stream": False,
                            "messages": [{"role": "user", "content": prompt, "images": [b64]}],
                        },
                        timeout=18,
                    )
                    if self._stop_event.is_set():
                        break
                    if r.ok:
                        content = r.json().get("message", {}).get("content", "")
                        m = re.search(r"\{.*\}", content, re.DOTALL)
                        if m:
                            plan = json.loads(m.group(0))
                            keys = [
                                str(k).lower()
                                for k in plan.get("keys", [])
                                if str(k).lower() in ACTION_INDEX and not str(k).lower().startswith("mouse_")
                            ]
                            hold_sec = max(0.08, min(1.2, float(plan.get("hold_ms", 300)) / 1000.0))
                            click = plan.get("click")
                            reason = str(plan.get("reason", ""))[:70]
                            self._emit_status(f"VLM: {keys or 'click'} — {reason}")

                            if not roblox_only or win32_input.is_roblox_foreground():
                                for k in keys:
                                    win32_input.key_down(k)
                                    self._held_keys.add(k)
                                if isinstance(click, list) and len(click) == 2 and win:
                                    cx = int(win.left + max(0.02, min(0.98, float(click[0]))) * win.width)
                                    cy = int(win.top + max(0.06, min(0.96, float(click[1]))) * win.height)
                                    win32_input.mouse_click("left", cx, cy)
                                self._stop_event.wait(hold_sec)
                                self._release_all_inputs()
                except Exception as exc:
                    self._emit_status(f"VLM step error: {exc}")
                    self._stop_event.wait(1.0)

    def _run_hf_vlm_loop(
        self,
        file_stem: str,
        analysis: DemoAnalysis,
        hf_model: str,
        use_gpu: bool,
        use_4bit: bool,
        roblox_only: bool,
        goal_prompt: str,
    ) -> None:
        playbook = analysis.vlm_analysis.strip()
        if not playbook:
            self._emit_status(f"First reading your recorded demo with {hf_model}...")
            try:
                playbook = analyze_demo_with_hf_vlm(
                    file_stem,
                    model_id=hf_model,
                    use_gpu=use_gpu,
                    use_4bit=use_4bit,
                    goal_hint=goal_prompt,
                    on_status=self._emit_status,
                )
            except Exception as exc:
                self._emit_status(f"HF VLM load failed: {exc}")
                return
        if goal_prompt.strip():
            playbook = f"User goal: {goal_prompt.strip()}\n{playbook}"

        allowed = [
            s.action for s in analysis.top_actions if not s.action.startswith("mouse_")
        ] or ["w", "a", "s", "d", "space", "e", "f", "1", "2", "3"]
        history: list[str] = []

        self._emit_status(f"HF VLM Active ({hf_model}) — watching Roblox...")
        with mss.mss() as sct:
            while not self._stop_event.is_set():
                if roblox_only and not win32_input.is_roblox_foreground():
                    self._release_all_inputs()
                    self._emit_status("Paused — focus Roblox window to resume HF VLM Agent")
                    self._stop_event.wait(0.3)
                    continue

                _arr, win, pil_img = capture_roblox_frame(sct, return_pil=True)
                if pil_img is None:
                    self._stop_event.wait(0.3)
                    continue

                try:
                    step = SHARED_HF_VLM.plan_live_action(
                        live_image=pil_img,
                        game_name=analysis.game_name,
                        playbook_summary=playbook,
                        allowed_keys=allowed,
                        recent_history=history,
                        model_id=hf_model,
                        use_gpu=use_gpu,
                        use_4bit=use_4bit,
                        on_status=self._emit_status,
                    )
                except Exception as exc:
                    self._emit_status(f"HF VLM inference error: {exc}")
                    self._stop_event.wait(1.0)
                    continue

                if self._stop_event.is_set():
                    break

                valid_keys = [
                    k for k in step.keys if k in ACTION_INDEX and not k.startswith("mouse_")
                ]
                act_summary = f"keys={valid_keys}, click={step.click} ({step.reason})"
                history.append(act_summary)
                if len(history) > 8:
                    history = history[-8:]

                self._emit_status(f"Sees: {step.observation} | Action: {valid_keys or ('click' if step.click else 'wait')} — {step.reason}")

                if not roblox_only or win32_input.is_roblox_foreground():
                    for k in valid_keys:
                        if win32_input.send_key_down_roblox(k):
                            self._held_keys.add(k)
                    if step.click is not None and win and win.width > 0 and win.height > 0:
                        cx = int(win.left + step.click[0] * win.width)
                        cy = int(win.top + step.click[1] * win.height)
                        win32_input.send_mouse_click_roblox("left", cx, cy)
                    self._stop_event.wait(step.hold_ms / 1000.0)
                    self._release_all_inputs()

    def _run_loop(
        self,
        file_stem: str,
        use_gpu: bool,
        backend: str,
        hf_model: str,
        hf_4bit: bool,
        ollama_model: str,
        fps: int,
        threshold: float,
        roblox_only: bool,
        goal_prompt: str,
    ) -> None:
        try:
            _data, analysis, _kf = load_demonstration(file_stem)
        except Exception as exc:
            self._emit_status(f"Failed to load demo: {exc}")
            self._running = False
            if self._on_state_changed:
                self._on_state_changed(False)
            return

        # Route to Hugging Face GPU VLM mode (best gameplay reading & goal understanding)
        if backend == "hf_vlm" and use_gpu:
            try:
                self._run_hf_vlm_loop(
                    file_stem, analysis, hf_model, use_gpu, hf_4bit, roblox_only, goal_prompt
                )
            finally:
                self._release_all_inputs()
                self._running = False
                if self._on_state_changed:
                    self._on_state_changed(False)
            return

        # Route to Ollama VLM mode if explicitly requested
        if backend == "ollama_vlm" and ollama_model and use_gpu:
            try:
                self._run_ollama_vlm_loop(analysis, ollama_model, roblox_only, goal_prompt)
            finally:
                self._release_all_inputs()
                self._running = False
                if self._on_state_changed:
                    self._on_state_changed(False)
            return

        # Load PyTorch CUDA/CPU policy if trained checkpoint exists, else fast NumPy visual imitation
        torch_model = None
        torch_device = None
        numpy_policy = None
        engine_label = "Visual Imitation (CPU)"

        ckpt_path = AI_MODELS_DIR / f"{file_stem}.pt"
        if backend != "cpu_imitation" and ckpt_path.exists():
            try:
                import torch

                torch_device = torch.device("cuda" if (use_gpu and torch.cuda.is_available()) else "cpu")
                ckpt = torch.load(ckpt_path, map_location=torch_device, weights_only=True)
                torch_model = _create_torch_policy_net().to(torch_device)
                torch_model.load_state_dict(ckpt["state_dict"])
                torch_model.eval()
                dev_name = torch.cuda.get_device_name(0) if torch_device.type == "cuda" else "CPU"
                engine_label = f"Neural Policy ({dev_name})"
            except Exception:
                torch_model = None

        if torch_model is None:
            numpy_policy = NumpyVisualPolicy(file_stem)

        self._emit_status(f"Active • {engine_label} • Goal: {analysis.game_name}")
        interval = 1.0 / float(max(2, min(10, fps)))
        prev_frame: np.ndarray | None = None
        stall_counter = 0
        move_keys = [s.action for s in analysis.top_actions if s.action in ("w", "a", "s", "d", "space")] or ["w", "space"]

        try:
            with mss.mss() as sct:
                while not self._stop_event.is_set():
                    t0 = time.perf_counter()
                    if roblox_only and not win32_input.is_roblox_foreground():
                        self._release_all_inputs()
                        self._emit_status(f"Paused (focus Roblox) • {engine_label}")
                        self._stop_event.wait(0.25)
                        continue

                    curr_frame, win, _ = capture_roblox_frame(sct, return_pil=False)
                    if prev_frame is None:
                        prev_frame = curr_frame

                    vis_delta, _hud_delta = compute_frame_deltas(prev_frame, curr_frame)

                    if torch_model is not None:
                        import torch

                        inp_np = _build_6ch_inputs(np.stack([prev_frame, curr_frame], axis=0))[1:2]
                        with torch.no_grad():
                            logits, clk, val = torch_model(torch.from_numpy(inp_np).to(torch_device))
                            probs = torch.sigmoid(logits)[0].cpu().numpy()
                            click_xy = (float(clk[0, 0].item()), float(clk[0, 1].item()))
                            goal_val = float(val[0].item())
                    else:
                        assert numpy_policy is not None
                        probs, click_xy, goal_val = numpy_policy.predict(curr_frame, prev_frame)

                    prev_frame = curr_frame

                    # Goal-progress stuck recovery: if screen barely changes for ~3.5s, perform a subtle recovery move
                    if vis_delta < 0.004:
                        stall_counter += 1
                    else:
                        stall_counter = 0

                    if stall_counter >= max(10, int(fps * 3.5)):
                        stall_counter = 0
                        self._release_all_inputs()
                        recover_key = random.choice(move_keys)
                        self._emit_status(f"Screen stalled — trying recovery nudge ({recover_key.upper()})")
                        win32_input.tap_key_roblox(recover_key, 0.18)
                        self._stop_event.wait(0.15)
                        continue

                    acted = self._apply_predicted_actions(probs, click_xy, threshold, win)
                    act_str = ", ".join(acted) if acted else "observing"
                    self._emit_status(f"{engine_label} | {act_str} | progress {int(goal_val * 100)}%")

                    dt = time.perf_counter() - t0
                    if dt < interval:
                        self._stop_event.wait(interval - dt)
        finally:
            self._release_all_inputs()
            self._running = False
            if self._on_state_changed:
                self._on_state_changed(False)
