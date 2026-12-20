"""Windows process lifecycle helpers: Roblox detection, single-instance mutexes, and auto-launch."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import subprocess
import sys
import winreg
from pathlib import Path

from . import win32_input

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

TH32CS_SNAPPROCESS = 0x00000002
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
ERROR_ALREADY_EXISTS = 183
SYNCHRONIZE = 0x00100000
EVENT_MODIFY_STATE = 0x0002
WAIT_OBJECT_0 = 0x00000000

OVERLAY_MUTEX_NAME = "Local\\ProtuBloxOverlayMutex_v1"
DAEMON_MUTEX_NAME = "Local\\ProtuBloxWatcherDaemonMutex_v1"
DAEMON_STOP_EVENT_NAME = "Local\\ProtuBloxWatcherStopEvent_v1"
MANUAL_QUIT_EVENT_NAME = "Local\\ProtuBloxManualQuitEvent_v1"
RUN_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_REG_VALUE = "ProtuBloxRobloxWatcher"
LEGACY_RUN_REG_VALUE = "BloxBarRobloxWatcher"

ROBLOX_CLIENT_EXES = {
    "robloxplayerbeta.exe",
}
ROBLOX_TRANSITION_EXES = {
    "robloxplayerbeta.exe",
    "robloxplayerlauncher.exe",
    "robloxplayerinstaller.exe",
}


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD),
        ("cntUsage", wt.DWORD),
        ("th32ProcessID", wt.DWORD),
        ("th32DefaultHeapID", ctypes.c_void_p),
        ("th32ModuleID", wt.DWORD),
        ("cntThreads", wt.DWORD),
        ("th32ParentProcessID", wt.DWORD),
        ("pcPriClassBase", wt.LONG),
        ("dwFlags", wt.DWORD),
        ("szExeFile", wt.WCHAR * 260),
    ]


kernel32.CreateToolhelp32Snapshot.argtypes = (wt.DWORD, wt.DWORD)
kernel32.CreateToolhelp32Snapshot.restype = wt.HANDLE
kernel32.Process32FirstW.argtypes = (wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W))
kernel32.Process32FirstW.restype = wt.BOOL
kernel32.Process32NextW.argtypes = (wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W))
kernel32.Process32NextW.restype = wt.BOOL
kernel32.CloseHandle.argtypes = (wt.HANDLE,)
kernel32.CloseHandle.restype = wt.BOOL
kernel32.CreateMutexW.argtypes = (ctypes.c_void_p, wt.BOOL, wt.LPCWSTR)
kernel32.CreateMutexW.restype = wt.HANDLE
kernel32.OpenMutexW.argtypes = (wt.DWORD, wt.BOOL, wt.LPCWSTR)
kernel32.OpenMutexW.restype = wt.HANDLE
kernel32.CreateEventW.argtypes = (ctypes.c_void_p, wt.BOOL, wt.BOOL, wt.LPCWSTR)
kernel32.CreateEventW.restype = wt.HANDLE
kernel32.OpenEventW.argtypes = (wt.DWORD, wt.BOOL, wt.LPCWSTR)
kernel32.OpenEventW.restype = wt.HANDLE
kernel32.SetEvent.argtypes = (wt.HANDLE,)
kernel32.SetEvent.restype = wt.BOOL
kernel32.ResetEvent.argtypes = (wt.HANDLE,)
kernel32.ResetEvent.restype = wt.BOOL
kernel32.WaitForSingleObject.argtypes = (wt.HANDLE, wt.DWORD)
kernel32.WaitForSingleObject.restype = wt.DWORD


def _snapshot_matching_pids(exe_names: set[str]) -> set[int]:
    """Return PIDs of all processes whose executable name is in `exe_names`."""
    pids: set[int] = set()
    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snap or snap == INVALID_HANDLE_VALUE:
        return pids
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        if not kernel32.Process32FirstW(snap, ctypes.byref(entry)):
            return pids
        while True:
            exe = entry.szExeFile.lower()
            if exe in exe_names:
                pids.add(int(entry.th32ProcessID))
            if not kernel32.Process32NextW(snap, ctypes.byref(entry)):
                break
        return pids
    finally:
        kernel32.CloseHandle(snap)


def get_roblox_client_pids() -> set[int]:
    """Return PIDs for active Roblox Player clients (desktop + UWP fallback)."""
    pids = _snapshot_matching_pids(ROBLOX_CLIENT_EXES)
    if not pids:
        win = win32_input.find_roblox_window()
        if win and win.hwnd:
            pid = wt.DWORD(0)
            win32_input.user32.GetWindowThreadProcessId(win.hwnd, ctypes.byref(pid))
            if pid.value:
                pids.add(int(pid.value))
    return pids


def is_roblox_running() -> bool:
    """True when Roblox Player is actively running/playing."""
    return bool(get_roblox_client_pids())


def is_roblox_fully_closed() -> bool:
    """True only when all Roblox client AND updater/launcher processes have exited."""
    if _snapshot_matching_pids(ROBLOX_TRANSITION_EXES):
        return False
    if win32_input.find_roblox_window() is not None:
        return False
    return True


def signal_manual_quit() -> None:
    """Notify the background watcher that the user explicitly clicked Quit in the tray."""
    h = kernel32.OpenEventW(EVENT_MODIFY_STATE, False, MANUAL_QUIT_EVENT_NAME)
    if h:
        kernel32.SetEvent(h)
        kernel32.CloseHandle(h)


class SingleInstanceGuard:
    """Holds a Windows named mutex to prevent duplicate instances."""

    def __init__(self, mutex_name: str) -> None:
        self.mutex_name = mutex_name
        self._handle: int | None = None
        self.already_running: bool = False

    def acquire(self) -> bool:
        ctypes.set_last_error(0)
        handle = kernel32.CreateMutexW(None, False, self.mutex_name)
        err = ctypes.get_last_error()
        if not handle:
            return False
        self._handle = handle
        if err == ERROR_ALREADY_EXISTS:
            self.already_running = True
            return False
        return True

    def release(self) -> None:
        if self._handle:
            kernel32.CloseHandle(self._handle)
            self._handle = None


def is_mutex_active(mutex_name: str) -> bool:
    h = kernel32.OpenMutexW(SYNCHRONIZE, False, mutex_name)
    if h:
        kernel32.CloseHandle(h)
        return True
    return False


def is_overlay_running() -> bool:
    return is_mutex_active(OVERLAY_MUTEX_NAME)


def is_watcher_daemon_running() -> bool:
    return is_mutex_active(DAEMON_MUTEX_NAME)


def _get_pythonw_executable() -> Path:
    exe = Path(sys.executable)
    pyw = exe.with_name("pythonw.exe")
    return pyw if pyw.exists() else exe


def _get_project_root() -> Path:
    return Path(__file__).resolve().parent.parent


def get_autolaunch_registered() -> bool:
    """Check whether the Roblox auto-launch watcher is registered in HKCU Startup."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_READ) as key:
            winreg.QueryValueEx(key, RUN_REG_VALUE)
            return True
    except FileNotFoundError:
        return False
    except OSError:
        return False


def start_watcher_daemon() -> bool:
    """Launch the background Roblox watcher daemon silently if not already running."""
    if is_watcher_daemon_running():
        return True
    pyw = _get_pythonw_executable()
    script = _get_project_root() / "bloxbar" / "roblox_launcher_daemon.py"
    if not script.exists():
        return False
    flags = (
        getattr(subprocess, "CREATE_NO_WINDOW", 0)
        | getattr(subprocess, "DETACHED_PROCESS", 0)
        | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    )
    try:
        subprocess.Popen(
            [str(pyw), str(script)],
            cwd=str(_get_project_root()),
            creationflags=flags,
            close_fds=True,
        )
        return True
    except OSError:
        return False


def stop_watcher_daemon() -> None:
    """Signal the running background Roblox watcher daemon to exit gracefully."""
    h = kernel32.OpenEventW(EVENT_MODIFY_STATE, False, DAEMON_STOP_EVENT_NAME)
    if h:
        kernel32.SetEvent(h)
        kernel32.CloseHandle(h)


def set_autolaunch_enabled(enabled: bool) -> bool:
    """Enable or disable auto-launching ProtuBlox whenever Roblox starts."""
    pyw = _get_pythonw_executable()
    script = _get_project_root() / "bloxbar" / "roblox_launcher_daemon.py"
    cmd = f'"{pyw}" "{script}"'
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_SET_VALUE
        ) as key:
            try:
                winreg.DeleteValue(key, LEGACY_RUN_REG_VALUE)
            except FileNotFoundError:
                pass
            if enabled:
                winreg.SetValueEx(key, RUN_REG_VALUE, 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(key, RUN_REG_VALUE)
                except FileNotFoundError:
                    pass
    except OSError:
        return False

    if enabled:
        start_watcher_daemon()
    else:
        stop_watcher_daemon()
    return True
