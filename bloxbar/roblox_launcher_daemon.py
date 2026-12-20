"""Ultra-lightweight background watcher that always launches ProtuBlox when Roblox is playing."""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

# Allow running directly via pythonw.exe bloxbar/roblox_launcher_daemon.py
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from bloxbar.process_lifecycle import (  # noqa: E402
    DAEMON_MUTEX_NAME,
    DAEMON_STOP_EVENT_NAME,
    MANUAL_QUIT_EVENT_NAME,
    SingleInstanceGuard,
    WAIT_OBJECT_0,
    get_roblox_client_pids,
    is_overlay_running,
    kernel32,
)


def _launch_overlay() -> None:
    exe = Path(sys.executable)
    pyw = exe.with_name("pythonw.exe")
    launcher = pyw if pyw.exists() else exe
    main_script = PROJECT_ROOT / "main.py"
    flags = (
        getattr(subprocess, "CREATE_NO_WINDOW", 0)
        | getattr(subprocess, "DETACHED_PROCESS", 0)
        | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    )
    subprocess.Popen(
        [str(launcher), str(main_script), "--auto-launched"],
        cwd=str(PROJECT_ROOT),
        creationflags=flags,
        close_fds=True,
    )


def main() -> int:
    guard = SingleInstanceGuard(DAEMON_MUTEX_NAME)
    if not guard.acquire():
        return 0

    stop_event = kernel32.CreateEventW(None, True, False, DAEMON_STOP_EVENT_NAME)
    manual_quit_event = kernel32.CreateEventW(None, True, False, MANUAL_QUIT_EVENT_NAME)

    dismissed_pids: set[int] = set()
    last_launch_ts: float = 0.0
    launch_cooldown_sec: float = 5.0

    try:
        while True:
            try:
                roblox_pids = get_roblox_client_pids()

                # Check if user explicitly clicked "Quit ProtuBlox" in the tray menu
                if manual_quit_event and kernel32.WaitForSingleObject(manual_quit_event, 0) == WAIT_OBJECT_0:
                    dismissed_pids = set(roblox_pids)
                    kernel32.ResetEvent(manual_quit_event)

                if roblox_pids:
                    # Prune exited PIDs so any fresh Roblox launch always triggers ProtuBlox
                    dismissed_pids.intersection_update(roblox_pids)
                    active_new_pids = roblox_pids - dismissed_pids
                    now = time.monotonic()
                    if active_new_pids and not is_overlay_running() and (now - last_launch_ts) >= launch_cooldown_sec:
                        _launch_overlay()
                        last_launch_ts = now
                else:
                    dismissed_pids.clear()
            except Exception:
                # Never let a transient Win32 error kill the watcher daemon
                pass

            # Kernel sleep for 1500ms (~0% CPU) — wakes immediately if stop_event is signaled
            if stop_event:
                res = kernel32.WaitForSingleObject(stop_event, 1500)
                if res == WAIT_OBJECT_0:
                    break
            else:
                time.sleep(1.5)
    finally:
        if stop_event:
            kernel32.CloseHandle(stop_event)
        if manual_quit_event:
            kernel32.CloseHandle(manual_quit_event)
        guard.release()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
