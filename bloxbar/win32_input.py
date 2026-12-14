"""Native Windows SendInput & Roblox window tracking helpers (no DLL injection)."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import time
from dataclasses import dataclass

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
try:
    dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)
except OSError:
    dwmapi = None

DWMWA_EXTENDED_FRAME_BOUNDS = 9

# Input types
INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
INPUT_HARDWARE = 2

# Keyboard flags
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
KEYEVENTF_SCANCODE = 0x0008

# Mouse flags
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_XDOWN = 0x0080
MOUSEEVENTF_XUP = 0x0100
MOUSEEVENTF_ABSOLUTE = 0x8000

XBUTTON1 = 0x0001
XBUTTON2 = 0x0002

# Marker in dwExtraInfo so our own pynput hook ignores synthetic events we sent
SYNTHETIC_EXTRA_INFO = 0x424C4F58  # "BLOX"

ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wt.LONG),
        ("dy", wt.LONG),
        ("mouseData", wt.DWORD),
        ("dwFlags", wt.DWORD),
        ("time", wt.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wt.WORD),
        ("wScan", wt.WORD),
        ("dwFlags", wt.DWORD),
        ("time", wt.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wt.DWORD),
        ("wParamL", wt.WORD),
        ("wParamH", wt.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("mi", MOUSEINPUT),
        ("ki", KEYBDINPUT),
        ("hi", HARDWAREINPUT),
    ]


class INPUT(ctypes.Structure):
    _fields_ = [
        ("type", wt.DWORD),
        ("union", _INPUT_UNION),
    ]


user32.SendInput.argtypes = (wt.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
user32.SendInput.restype = wt.UINT
user32.MapVirtualKeyW.argtypes = (wt.UINT, wt.UINT)
user32.MapVirtualKeyW.restype = wt.UINT

# Virtual-key table for normalized key names
VK_MAP: dict[str, int] = {
    # Letters
    **{chr(c): c - 32 for c in range(ord("a"), ord("z") + 1)},
    # Top-row digits
    **{str(d): 0x30 + d for d in range(10)},
    # Function keys
    **{f"f{i}": 0x6F + i for i in range(1, 25)},
    # Control & navigation
    "space": 0x20,
    "enter": 0x0D,
    "return": 0x0D,
    "tab": 0x09,
    "esc": 0x1B,
    "escape": 0x1B,
    "backspace": 0x08,
    "delete": 0x2E,
    "insert": 0x2D,
    "home": 0x24,
    "end": 0x23,
    "page_up": 0x21,
    "page_down": 0x22,
    "up": 0x26,
    "down": 0x28,
    "left": 0x25,
    "right": 0x27,
    "shift": 0x10,
    "shift_l": 0xA0,
    "shift_r": 0xA1,
    "ctrl": 0x11,
    "ctrl_l": 0xA2,
    "ctrl_r": 0xA3,
    "alt": 0x12,
    "alt_l": 0xA4,
    "alt_r": 0xA5,
    "caps_lock": 0x14,
    # Punctuation
    "-": 0xBD,
    "=": 0xBB,
    "[": 0xDB,
    "]": 0xDD,
    "\\": 0xDC,
    ";": 0xBA,
    "'": 0xDE,
    ",": 0xBC,
    ".": 0xBE,
    "/": 0xBF,
    "`": 0xC0,
}

EXTENDED_VKS = {
    0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28,
    0x2D, 0x2E, 0xA3, 0xA5,
}


def _send_input(*inputs: INPUT) -> None:
    arr = (INPUT * len(inputs))(*inputs)
    user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))


def normalize_key_name(key: str) -> str:
    k = key.strip().lower()
    aliases = {
        "return": "enter",
        "escape": "esc",
        "control": "ctrl",
        "control_l": "ctrl_l",
        "control_r": "ctrl_r",
        "lshift": "shift_l",
        "rshift": "shift_r",
        "lctrl": "ctrl_l",
        "rctrl": "ctrl_r",
        "lalt": "alt_l",
        "ralt": "alt_r",
    }
    return aliases.get(k, k)


def key_down(key: str) -> bool:
    name = normalize_key_name(key)
    vk = VK_MAP.get(name)
    if vk is None:
        return False
    scan = user32.MapVirtualKeyW(vk, 0)
    flags = KEYEVENTF_SCANCODE
    if vk in EXTENDED_VKS:
        flags |= KEYEVENTF_EXTENDEDKEY
    inp = INPUT(
        type=INPUT_KEYBOARD,
        union=_INPUT_UNION(
            ki=KEYBDINPUT(
                wVk=0,
                wScan=scan,
                dwFlags=flags,
                time=0,
                dwExtraInfo=SYNTHETIC_EXTRA_INFO,
            )
        ),
    )
    _send_input(inp)
    return True


def key_up(key: str) -> bool:
    name = normalize_key_name(key)
    vk = VK_MAP.get(name)
    if vk is None:
        return False
    scan = user32.MapVirtualKeyW(vk, 0)
    flags = KEYEVENTF_SCANCODE | KEYEVENTF_KEYUP
    if vk in EXTENDED_VKS:
        flags |= KEYEVENTF_EXTENDEDKEY
    inp = INPUT(
        type=INPUT_KEYBOARD,
        union=_INPUT_UNION(
            ki=KEYBDINPUT(
                wVk=0,
                wScan=scan,
                dwFlags=flags,
                time=0,
                dwExtraInfo=SYNTHETIC_EXTRA_INFO,
            )
        ),
    )
    _send_input(inp)
    return True


def tap_key(key: str, hold_sec: float = 0.04) -> None:
    if key_down(key):
        time.sleep(max(0.01, hold_sec))
        key_up(key)


def send_unicode_char(ch: str) -> None:
    code = ord(ch)
    down = INPUT(
        type=INPUT_KEYBOARD,
        union=_INPUT_UNION(
            ki=KEYBDINPUT(
                wVk=0,
                wScan=code,
                dwFlags=KEYEVENTF_UNICODE,
                time=0,
                dwExtraInfo=SYNTHETIC_EXTRA_INFO,
            )
        ),
    )
    up = INPUT(
        type=INPUT_KEYBOARD,
        union=_INPUT_UNION(
            ki=KEYBDINPUT(
                wVk=0,
                wScan=code,
                dwFlags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP,
                time=0,
                dwExtraInfo=SYNTHETIC_EXTRA_INFO,
            )
        ),
    )
    _send_input(down, up)


def type_text(text: str, delay_sec: float = 0.03, press_enter: bool = True) -> None:
    for ch in text:
        send_unicode_char(ch)
        if delay_sec > 0:
            time.sleep(delay_sec)
    if press_enter:
        time.sleep(0.05)
        tap_key("enter", 0.04)


def move_mouse(x: int, y: int) -> None:
    user32.SetCursorPos(int(x), int(y))


def mouse_down(button: str = "left", x: int | None = None, y: int | None = None) -> None:
    if x is not None and y is not None:
        move_mouse(x, y)
    btn = button.lower()
    flag, data = {
        "left": (MOUSEEVENTF_LEFTDOWN, 0),
        "right": (MOUSEEVENTF_RIGHTDOWN, 0),
        "middle": (MOUSEEVENTF_MIDDLEDOWN, 0),
        "x1": (MOUSEEVENTF_XDOWN, XBUTTON1),
        "x2": (MOUSEEVENTF_XDOWN, XBUTTON2),
    }.get(btn, (MOUSEEVENTF_LEFTDOWN, 0))
    inp = INPUT(
        type=INPUT_MOUSE,
        union=_INPUT_UNION(
            mi=MOUSEINPUT(
                dx=0,
                dy=0,
                mouseData=data,
                dwFlags=flag,
                time=0,
                dwExtraInfo=SYNTHETIC_EXTRA_INFO,
            )
        ),
    )
    _send_input(inp)


def mouse_up(button: str = "left", x: int | None = None, y: int | None = None) -> None:
    if x is not None and y is not None:
        move_mouse(x, y)
    btn = button.lower()
    flag, data = {
        "left": (MOUSEEVENTF_LEFTUP, 0),
        "right": (MOUSEEVENTF_RIGHTUP, 0),
        "middle": (MOUSEEVENTF_MIDDLEUP, 0),
        "x1": (MOUSEEVENTF_XUP, XBUTTON1),
        "x2": (MOUSEEVENTF_XUP, XBUTTON2),
    }.get(btn, (MOUSEEVENTF_LEFTUP, 0))
    inp = INPUT(
        type=INPUT_MOUSE,
        union=_INPUT_UNION(
            mi=MOUSEINPUT(
                dx=0,
                dy=0,
                mouseData=data,
                dwFlags=flag,
                time=0,
                dwExtraInfo=SYNTHETIC_EXTRA_INFO,
            )
        ),
    )
    _send_input(inp)


def mouse_click(button: str = "left", x: int | None = None, y: int | None = None) -> None:
    mouse_down(button, x, y)
    time.sleep(0.015)
    mouse_up(button)


@dataclass
class WindowRect:
    hwnd: int
    left: int
    top: int
    right: int
    bottom: int
    title: str

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top


_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def _get_process_name(hwnd: int) -> str:
    pid = wt.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value:
        return ""
    hproc = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not hproc:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(512)
        size = wt.DWORD(512)
        if kernel32.QueryFullProcessImageNameW(hproc, 0, buf, ctypes.byref(size)):
            return buf.value.rsplit("\\", 1)[-1].lower()
    finally:
        kernel32.CloseHandle(hproc)
    return ""


def _get_window_title(hwnd: int) -> str:
    length = user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value


def _get_window_class(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def _is_roblox_hwnd(hwnd: int) -> bool:
    if not hwnd or not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
        return False
    cls = _get_window_class(hwnd)
    title = _get_window_title(hwnd)
    if cls == "WINDOWSCLIENT" and "roblox" in title.lower():
        return True
    proc = _get_process_name(hwnd)
    if proc in ("robloxplayerbeta.exe", "windows10universal.exe") and "roblox" in title.lower():
        return True
    return False


def _get_visible_window_rect(hwnd: int) -> wt.RECT | None:
    rect = wt.RECT()
    if dwmapi is not None:
        hr = dwmapi.DwmGetWindowAttribute(
            wt.HWND(hwnd),
            wt.DWORD(DWMWA_EXTENDED_FRAME_BOUNDS),
            ctypes.byref(rect),
            ctypes.sizeof(rect),
        )
        if hr == 0 and (rect.right - rect.left) >= 200 and (rect.bottom - rect.top) >= 150:
            return rect
    if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return rect
    return None


def find_roblox_window() -> WindowRect | None:
    """Locate the main visible Roblox Player window and return its visible screen bounds."""
    found: list[WindowRect] = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def _enum_cb(hwnd: int, _lparam: int) -> bool:
        if _is_roblox_hwnd(hwnd):
            rect = _get_visible_window_rect(hwnd)
            if rect and (rect.right - rect.left) >= 200 and (rect.bottom - rect.top) >= 150:
                found.append(
                    WindowRect(
                        hwnd=hwnd,
                        left=rect.left,
                        top=rect.top,
                        right=rect.right,
                        bottom=rect.bottom,
                        title=_get_window_title(hwnd),
                    )
                )
                return False
        return True

    user32.EnumWindows(_enum_cb, 0)
    return found[0] if found else None


def get_foreground_hwnd() -> int:
    return int(user32.GetForegroundWindow() or 0)


def get_foreground_pid() -> int:
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return 0
    pid = wt.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(pid.value)


def is_roblox_foreground() -> bool:
    """Return True if the Roblox Player client is currently the foreground window."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return False
    return _is_roblox_hwnd(hwnd)


def is_hwnd_minimized(hwnd: int) -> bool:
    return bool(hwnd and user32.IsIconic(hwnd))


def focus_roblox_window() -> bool:
    """Bring the Roblox Player window to the foreground if running."""
    win = find_roblox_window()
    if not win:
        return False
    user32.SetForegroundWindow(win.hwnd)
    return True
