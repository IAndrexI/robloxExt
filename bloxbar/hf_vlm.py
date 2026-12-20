"""Hugging Face Vision-Language Model (Qwen3-VL) gameplay reader and goal-seeking planner."""

from __future__ import annotations

import base64
import gc
import io
import json
import os
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from PIL import Image

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

HF_VLM_PRESETS: list[tuple[str, str]] = [
    ("Qwen/Qwen3-VL-8B-Instruct", "Qwen3-VL-8B (Best for RTX 5080 16GB, 4-bit)"),
    ("Qwen/Qwen3-VL-4B-Instruct", "Qwen3-VL-4B (Faster Realtime, 4-bit / BF16)"),
    ("Qwen/Qwen2.5-VL-7B-Instruct", "Qwen2.5-VL-7B (Classic GUI Agent, 4-bit)"),
    ("OpenGVLab/InternVL3-8B", "InternVL3-8B (Open-Source Vision-Language)"),
    ("google/gemma-3-12b-it", "Gemma 3 12B IT (Google Multimodal)"),
]


def is_hf_stack_available() -> tuple[bool, bool]:
    """Return (transformers_installed, bitsandbytes_installed)."""
    has_tf = False
    has_bnb = False
    try:
        import transformers  # noqa: F401
        import accelerate  # noqa: F401

        has_tf = True
    except Exception:
        pass
    try:
        import bitsandbytes  # noqa: F401

        has_bnb = True
    except Exception:
        pass
    return has_tf, has_bnb


def _b64_to_pil(b64_str: str) -> Image.Image:
    raw = base64.b64decode(b64_str)
    return Image.open(io.BytesIO(raw)).convert("RGB")


@dataclass
class VLMPlanStep:
    observation: str
    keys: list[str]
    hold_ms: int
    click: tuple[float, float] | None
    reason: str


class HFGameplayVLM:
    """Manages a local Hugging Face VLM (Qwen3-VL) on GPU for deep gameplay understanding & planning."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._model: Any = None
        self._processor: Any = None
        self._loaded_model_id: str = ""
        self._loaded_4bit: bool = True
        self._device_label: str = ""

    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    @property
    def loaded_model_id(self) -> str:
        return self._loaded_model_id

    @property
    def device_label(self) -> str:
        return self._device_label

    def unload(self) -> None:
        """Free GPU VRAM immediately."""
        with self._lock:
            self._model = None
            self._processor = None
            self._loaded_model_id = ""
            self._device_label = ""
            gc.collect()
            try:
                import torch

                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            except Exception:
                pass

    def ensure_loaded(
        self,
        model_id: str,
        use_gpu: bool = True,
        use_4bit: bool = True,
        on_status: Callable[[str], None] | None = None,
    ) -> None:
        with self._lock:
            if (
                self._model is not None
                and self._loaded_model_id == model_id
                and self._loaded_4bit == use_4bit
            ):
                return

        # Release any previous model before loading the new one
        self.unload()

        import torch
        from transformers import AutoModelForImageTextToText, AutoProcessor

        cuda_ok = use_gpu and torch.cuda.is_available()
        has_tf, has_bnb = is_hf_stack_available()
        if not has_tf:
            raise RuntimeError("Hugging Face transformers/accelerate not installed.")

        is_local_dir = Path(model_id).exists()
        quant_str = "4-bit NF4 CUDA" if (cuda_ok and use_4bit and has_bnb) else ("BF16 CUDA" if cuda_ok else "CPU")
        if on_status:
            src_kind = "local folder" if is_local_dir else "Hugging Face"
            on_status(f"Loading {model_id} from {src_kind} ({quant_str})...")

        processor = AutoProcessor.from_pretrained(
            model_id,
            min_pixels=256 * 28 * 28,
            max_pixels=640 * 28 * 28,
            local_files_only=is_local_dir,
            trust_remote_code=True,
        )

        load_kwargs: dict[str, Any] = {
            "low_cpu_mem_usage": True,
            "local_files_only": is_local_dir,
            "trust_remote_code": True,
        }
        if cuda_ok:
            if use_4bit and has_bnb:
                from transformers import BitsAndBytesConfig

                load_kwargs["quantization_config"] = BitsAndBytesConfig(
                    load_in_4bit=True,
                    bnb_4bit_compute_dtype=torch.bfloat16,
                    bnb_4bit_quant_type="nf4",
                    bnb_4bit_use_double_quant=True,
                )
                load_kwargs["device_map"] = {"": 0}
            else:
                load_kwargs["dtype"] = torch.bfloat16
                load_kwargs["device_map"] = {"": 0}
        else:
            load_kwargs["dtype"] = torch.float32

        model = AutoModelForImageTextToText.from_pretrained(model_id, **load_kwargs)
        model.eval()

        vram_note = ""
        if cuda_ok:
            alloc_gb = torch.cuda.memory_allocated(0) / (1024**3)
            dev_name = torch.cuda.get_device_name(0).replace("NVIDIA GeForce ", "")
            vram_note = f"{dev_name} ({alloc_gb:.1f} GB VRAM)"
        else:
            vram_note = "CPU"

        with self._lock:
            self._model = model
            self._processor = processor
            self._loaded_model_id = model_id
            self._loaded_4bit = use_4bit
            self._device_label = vram_note

        if on_status:
            on_status(f"Loaded {model_id} on {vram_note}")

    def _generate(
        self,
        images: list[Image.Image],
        prompt_text: str,
        max_new_tokens: int = 320,
    ) -> str:
        import torch

        with self._lock:
            if self._model is None or self._processor is None:
                raise RuntimeError("VLM model is not loaded.")
            model = self._model
            processor = self._processor

            content: list[dict[str, Any]] = []
            for img in images:
                content.append({"type": "image", "image": img})
            content.append({"type": "text", "text": prompt_text})

            messages = [{"role": "user", "content": content}]
            text = processor.apply_chat_template(
                messages,
                tokenize=False,
                add_generation_prompt=True,
            )
            inputs = processor(
                text=[text],
                images=images,
                padding=True,
                return_tensors="pt",
            )
            target_dev = next(model.parameters()).device
            inputs = {k: v.to(target_dev) if hasattr(v, "to") else v for k, v in inputs.items()}

            with torch.inference_mode():
                output_ids = model.generate(
                    **inputs,
                    max_new_tokens=max_new_tokens,
                    do_sample=False,
                )

            in_len = inputs["input_ids"].shape[1]
            trimmed = output_ids[:, in_len:]
            decoded = processor.batch_decode(
                trimmed,
                skip_special_tokens=True,
                clean_up_tokenization_spaces=True,
            )
            return decoded[0].strip() if decoded else ""

    def understand_gameplay_demo(
        self,
        game_name: str,
        keyframes_b64: list[str],
        timeline_notes: list[str],
        top_keys_summary: str,
        goal_hint: str = "",
        model_id: str = "Qwen/Qwen3-VL-8B-Instruct",
        use_gpu: bool = True,
        use_4bit: bool = True,
        on_status: Callable[[str], None] | None = None,
    ) -> dict[str, str]:
        """Read sequential screenshots + input timeline to deeply understand player method & goal."""
        if not keyframes_b64:
            return {
                "summary": "No keyframes available in this demo. Record a new clip with 'Watch Me Play'.",
                "activity": "",
                "key_mechanics": "",
                "reward": "",
                "strategy": "",
            }

        self.ensure_loaded(model_id, use_gpu=use_gpu, use_4bit=use_4bit, on_status=on_status)
        if on_status:
            on_status(f"Reading {len(keyframes_b64[:4])} gameplay frames with {model_id}...")

        imgs = [_b64_to_pil(b) for b in keyframes_b64[:4]]
        timeline_txt = "\n".join(timeline_notes[:4]) if timeline_notes else f"Top inputs: {top_keys_summary}"

        prompt = (
            f"You are an expert Roblox gameplay analyst watching {len(imgs)} chronological screenshots "
            f"from '{game_name}'.\n"
            f"Player input timeline observed during these frames:\n{timeline_txt}\n"
            f"Overall most used inputs: {top_keys_summary}\n"
            f"{('Player goal note: ' + goal_hint + chr(10)) if goal_hint else ''}"
            "Carefully read ALL visible UI text, HUD counters (money/coins/XP/levels/quests), prompts "
            "(like [E] Interact, buttons, toolbars), and visual changes from frame 1 to the last frame.\n"
            "Respond ONLY with valid JSON containing these 4 concise string fields:\n"
            '{"activity": "what the player is doing in the game", '
            '"key_mechanics": "what each key or mouse click does based on the frames", '
            '"reward": "what counter/item/progress increases as a result", '
            '"strategy": "clear repeatable step-by-step method an AI should follow to achieve the same goal"}'
        )

        raw = self._generate(imgs, prompt, max_new_tokens=360)
        parsed: dict[str, str] = {}
        m = re.search(r"\{.*\}", raw, re.DOTALL)
        if m:
            try:
                obj = json.loads(m.group(0))
                if isinstance(obj, dict):
                    parsed = {k: str(v).strip() for k, v in obj.items()}
            except Exception:
                pass

        if parsed.get("activity") or parsed.get("strategy"):
            summary = (
                f"Activity: {parsed.get('activity', '')}\n"
                f"Keys: {parsed.get('key_mechanics', '')}\n"
                f"Reward/Goal: {parsed.get('reward', '')}\n"
                f"AI Strategy: {parsed.get('strategy', '')}"
            ).strip()
            parsed["summary"] = summary
            return parsed

        return {
            "summary": raw or "Model returned an empty analysis.",
            "activity": raw,
            "key_mechanics": "",
            "reward": "",
            "strategy": raw,
        }

    def plan_live_action(
        self,
        live_image: Image.Image,
        game_name: str,
        playbook_summary: str,
        allowed_keys: list[str],
        recent_history: list[str],
        model_id: str = "Qwen/Qwen3-VL-8B-Instruct",
        use_gpu: bool = True,
        use_4bit: bool = True,
        on_status: Callable[[str], None] | None = None,
    ) -> VLMPlanStep:
        """Inspect a live Roblox frame and decide the next concrete key/click action toward the goal."""
        self.ensure_loaded(model_id, use_gpu=use_gpu, use_4bit=use_4bit, on_status=on_status)

        hist_txt = "; ".join(recent_history[-4:]) if recent_history else "just started"
        keys_txt = ", ".join(allowed_keys) if allowed_keys else "w, a, s, d, space, e, f, 1, 2, 3"

        prompt = (
            f"You are controlling a Roblox player in '{game_name}'.\n"
            f"Learned gameplay strategy & goal:\n{playbook_summary}\n"
            f"Recent actions taken: {hist_txt}\n"
            f"Allowed keyboard keys: [{keys_txt}]\n"
            "Read the current screenshot carefully (buttons, prompts like [E], targets, obstacles, HUD). "
            "Choose the single best next action to achieve the same goal. "
            "If clicking an on-screen button or object, give normalized [x, y] coordinates from 0.0 to 1.0 "
            "(0.0,0.0 = top-left, 1.0,1.0 = bottom-right), otherwise null.\n"
            "Respond ONLY with valid JSON:\n"
            '{"observation": "briefly what you see on screen", '
            '"keys": ["w"], "hold_ms": 400, "click": null, "reason": "why this moves toward goal"}'
        )

        raw = self._generate([live_image], prompt, max_new_tokens=160)
        m = re.search(r"\{.*\}", raw, re.DOTALL)
        if not m:
            return VLMPlanStep(
                observation="Parsing output",
                keys=[],
                hold_ms=250,
                click=None,
                reason=raw[:80],
            )
        try:
            obj = json.loads(m.group(0))
        except Exception:
            return VLMPlanStep("JSON retry", [], 250, None, raw[:80])

        keys = [str(k).lower().strip() for k in obj.get("keys", []) if isinstance(k, str)]
        hold_ms = max(80, min(1500, int(obj.get("hold_ms", 350) or 350)))
        click_raw = obj.get("click")
        click_xy: tuple[float, float] | None = None
        if isinstance(click_raw, list) and len(click_raw) == 2:
            try:
                cx = max(0.02, min(0.98, float(click_raw[0])))
                cy = max(0.05, min(0.96, float(click_raw[1])))
                click_xy = (cx, cy)
            except Exception:
                click_xy = None

        return VLMPlanStep(
            observation=str(obj.get("observation", ""))[:90],
            keys=keys,
            hold_ms=hold_ms,
            click=click_xy,
            reason=str(obj.get("reason", ""))[:90],
        )


# Shared singleton so loaded weights stay hot in VRAM across analysis & live runs
SHARED_HF_VLM = HFGameplayVLM()
