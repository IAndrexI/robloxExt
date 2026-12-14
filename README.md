# ProtuBlox — Roblox Codes, Macros, Keybinds & AI Overlay

**ProtuBlox** is a lightweight, frameless Windows desktop HUD that attaches tightly to the top edge of your Roblox Player client. It automatically detects the game you just joined, searches for active promo codes, and includes a built-in macro recorder, custom keybind remapper, auto-clicker, anti-AFK guard, and an optional GPU-accelerated gameplay AI agent.

> **100% external & safe:** ProtuBlox never injects DLLs or reads Roblox memory. It reads standard local Roblox log files (`%LocalAppData%\Roblox\logs`) to detect your joined Place/Universe ID and uses standard Windows `SendInput` APIs for macros and keybindings.

---

## Features

- **Always-Present Top-Bar HUD Attached to Roblox**
  - Tracks Roblox's visible DWM window bounds smoothly (~25 FPS) with HiDPI support.
  - Clicking **Hide** shrinks ProtuBlox into a tiny, always-clickable **`ProtuBlox [Open]`** mini tab at the top edge so you can reopen it anytime (or press `F9`).
  - Clear, text-labeled controls (`Codes`, `Click`, `AFK`, `Macro`, `AI`, `Menu`, `Hide`) — zero ambiguous emojis.
  - Dynamically resizes the expanded drawer so empty states (such as when no codes are available) stay compact instead of blocking your screen.
- **Automatic Game Detection & Code Finder (`Codes`)**
  - Tails `%LocalAppData%\Roblox\logs` in real time to detect newly joined games and resolves game metadata via the official Roblox Games API.
  - Searches official game descriptions + top Roblox code guides in parallel, filtering out expired code sections.
  - **One-Click Copy**, **Auto-Type** (focuses Roblox and types exact Unicode characters + optional Enter), manual search for any game, and persistent **Used ✓** tracking.
- **Macro Recorder & Looper (`Macros`)**
  - Record keyboard & mouse sequences with optional mouse-movement tracking.
  - Adjust playback **speed** (`0.25x–5.0x`) and **loop count** (`0 = ∞` infinite loop or finite repeats).
  - Automatic key-release cleanup on stop so keys never get stuck down.
- **Custom Keybind Remapper (`Keybinds`)**
  - Remap any keyboard key or mouse side button (`Mouse X1`, `Mouse X2`, `Mouse Middle`) to another key, a saved macro, Auto-Clicker, Anti-AFK, or Menu Toggle.
  - Optional **Roblox Only** scope so binds never interfere with other apps.
- **Built-in Auto-Clicker & Anti-AFK (`Settings`)**
  - Configurable **Auto-Clicker** (`1–40 CPS`, Left/Right button, custom hotkey, Roblox-only guard).
  - **Anti-AFK** pulse (`Space Jump` or `W/S Micro Nudge` at custom intervals) to prevent Roblox's 20-minute idle kick.
- **Auto-Launch & Auto-Close with Roblox (`Settings`)**
  - Enabled by default: a zero-CPU background watcher (`bloxbar/roblox_launcher_daemon.py`) automatically launches ProtuBlox whenever Roblox Player starts.
  - Auto-close exits ProtuBlox cleanly after a 6-second grace period (surviving server hops) once Roblox closes.
- **Optional GPU AI Gameplay Analyzer & Imitation Agent (`AI Agent`)**
  - **Strict opt-in GPU toggle** (`Allow GPU Usage`): off by default until you turn it on.
  - **Hugging Face `Qwen/Qwen3-VL-8B-Instruct` (4-bit NF4 on CUDA, ~6.5 GB VRAM)** — recommended flagship open-weight GUI & game-screen VLM for 16 GB GPUs (RTX 5080), plus `Qwen/Qwen3-VL-4B-Instruct` (faster realtime) and `Qwen/Qwen2.5-VL-7B-Instruct`.
  - **Deep Gameplay Reading (`Watch Me Play` → `Analyze Gameplay (GPU)`)**: records chronological `768×432` gameplay frames paired with your exact key/click timeline, then uses Qwen3-VL to read on-screen UI text, HUD counters, prompts, and rewards to produce a structured step-by-step goal strategy.
  - **Goal-Seeking Live Agent (`Run AI Agent`)**: inspects live Roblox screens with Qwen3-VL to execute the keys/clicks needed to achieve the same goal, with an instant **Free VRAM** button and `F8` emergency stop.
  - **Fast Local Policy & CPU Fallback**: also supports a fast 5 FPS PyTorch CUDA CNN behavioral-cloning policy or zero-GPU CPU visual imitation.

---

## Default Hotkeys

| Hotkey | Action |
| --- | --- |
| `F9` | Expand / Collapse overlay menu |
| `F8` | **Emergency Stop All** (stops active macros, recording, and auto-clicker) |
| `F6` | Toggle Auto-Clicker |

All hotkeys can be rebound inside the **⚙ Tools** tab.

---

## Quick Start (Windows)

### Option 1 — One-Click Launcher
Double-click **`run.bat`**. On the first run it automatically creates `.venv`, installs dependencies, and launches BloxBar without a console window.

### Optional GPU Setup (NVIDIA CUDA)
To enable fast GPU neural training & inference for the **🤖 AI** tab on NVIDIA GPUs, double-click **`install_gpu.bat`** (installs `torch` with CUDA 12.8). You can also optionally pull a local Ollama vision model such as `ollama pull qwen2.5vl:7b` for VLM gameplay explanations and goal planning.

### Option 2 — Manual Terminal Setup
```powershell
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

### Running Tests
```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

---

## Project Structure

```text
├── main.py                    # Application entry point
├── run.bat                    # One-click Windows launcher
├── install_gpu.bat            # Optional PyTorch CUDA GPU installer
├── requirements.txt           # Core Python dependencies
├── requirements-gpu.txt       # Optional NVIDIA CUDA PyTorch dependency
├── bloxbar/
│   ├── config.py              # Persistent JSON storage for settings, macros, binds, used codes
│   ├── win32_input.py         # Native Win32 SendInput (hardware scan codes + Unicode) & window tracking
│   ├── process_lifecycle.py   # Single-instance mutex, Roblox process detector, HKCU Startup registration
│   ├── roblox_launcher_daemon.py # Ultra-lightweight background watcher that launches BloxBar with Roblox
│   ├── roblox_watcher.py      # Real-time Roblox log watcher & Games API resolver
│   ├── code_finder.py         # Multi-source active code finder & HTML parser
│   ├── macro_engine.py        # Macro recorder/looper, Auto-Clicker, and Anti-AFK engine
│   ├── keybind_engine.py      # Global hotkey & key remapping engine with loop protection
│   ├── ai_recorder.py         # Synchronized Roblox frame+input recorder & visual outcome analyzer
│   ├── ai_agent.py            # Optional GPU PyTorch CUDA policy + Ollama VLM + CPU visual imitation agent
│   └── ui/
│       ├── overlay_window.py  # Frameless always-on-top expandable pill & drawer
│       ├── codes_tab.py       # Game code search, Copy, Auto-Type, and redeemed tracker
│       ├── macros_tab.py      # Macro recording, speed/loop config, and playback UI
│       ├── keybinds_tab.py    # Key capture and bind management UI
│       ├── ai_tab.py          # Optional GPU AI observer, analyzer, trainer, and runner UI
│       ├── tools_tab.py       # Auto-Clicker, Anti-AFK, auto-launch/close, docking, and hotkey settings
│       └── theme.py           # Dark glassmorphic Qt stylesheet
└── tests/
    └── test_core.py           # Unit tests for log parsing, code extraction, lifecycle, and AI analysis
```
