# BloxBar — Roblox Codes, Macros & Keybinds Overlay

**BloxBar** is a lightweight, frameless Windows desktop overlay that floats as a small expandable bar right along the top of your Roblox Player window. It automatically detects the game you just joined, searches for active promo codes, and includes a built-in macro recorder, custom keybind remapper, auto-clicker, and anti-AFK guard.

> **100% external & safe:** BloxBar never injects DLLs or reads Roblox memory. It reads standard local Roblox log files (`%LocalAppData%\Roblox\logs`) to detect your joined Place/Universe ID and uses standard Windows `SendInput` APIs for macros and keybindings.

---

## Features

- **Compact Expandable Top-Tab Bar**
  - Floats neatly on top of the Roblox Player window (auto-tracks window movement) or can be dragged anywhere on screen.
  - Collapsed pill shows the detected game, live code count badge, quick toggles (`⚡` Auto-Clicker, `🌙` Anti-AFK, `●` Macros), and expand button (`▾`).
  - Minimizes cleanly to the Windows system tray.
- **Automatic Game Detection & Code Finder (`🎁 Codes`)**
  - Tails `%LocalAppData%\Roblox\logs` in real time to detect newly joined games and resolves game metadata via the official Roblox Games API.
  - Searches official game descriptions + top Roblox code guides in parallel, filtering out expired code sections.
  - **One-Click Copy**, **Auto-Type** (focuses Roblox and types exact Unicode characters + optional Enter), manual search for any game, and persistent **Used ✓** tracking.
- **Macro Recorder & Looper (`🎬 Macros`)**
  - Record keyboard & mouse sequences with optional mouse-movement tracking.
  - Adjust playback **speed** (`0.25x–5.0x`) and **loop count** (`0 = ∞` infinite loop or finite repeats).
  - Automatic key-release cleanup on stop so keys never get stuck down.
- **Custom Keybind Remapper (`⌨ Keybinds`)**
  - Remap any keyboard key or mouse side button (`Mouse X1`, `Mouse X2`, `Mouse Middle`) to another key, a saved macro, Auto-Clicker, Anti-AFK, or Menu Toggle.
  - Optional **Roblox Only** scope so binds never interfere with other apps.
- **Built-in Auto-Clicker & Anti-AFK (`⚙ Tools`)**
  - Configurable **Auto-Clicker** (`1–40 CPS`, Left/Right button, custom hotkey, Roblox-only guard).
  - **Anti-AFK** pulse (`Space Jump` or `W/S Micro Nudge` at custom intervals) to prevent Roblox's 20-minute idle kick.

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
├── requirements.txt           # Python dependencies
├── bloxbar/
│   ├── config.py              # Persistent JSON storage for settings, macros, binds, used codes
│   ├── win32_input.py         # Native Win32 SendInput (hardware scan codes + Unicode) & window tracking
│   ├── roblox_watcher.py      # Real-time Roblox log watcher & Games API resolver
│   ├── code_finder.py         # Multi-source active code finder & HTML parser
│   ├── macro_engine.py        # Macro recorder/looper, Auto-Clicker, and Anti-AFK engine
│   ├── keybind_engine.py      # Global hotkey & key remapping engine with loop protection
│   └── ui/
│       ├── overlay_window.py  # Frameless always-on-top expandable pill & drawer
│       ├── codes_tab.py       # Game code search, Copy, Auto-Type, and redeemed tracker
│       ├── macros_tab.py      # Macro recording, speed/loop config, and playback UI
│       ├── keybinds_tab.py    # Key capture and bind management UI
│       ├── tools_tab.py       # Auto-Clicker, Anti-AFK, docking, opacity, and hotkey settings
│       └── theme.py           # Dark glassmorphic Qt stylesheet
└── tests/
    └── test_core.py           # Unit tests for log parsing, code extraction, and config persistence
```
