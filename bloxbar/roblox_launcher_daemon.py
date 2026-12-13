"""Ultra-lightweight background watcher that launches BloxBar whenever Roblox starts."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

# Allow running directly via pythonw.exe bloxbar/roblox_launcher_daemon.py
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from bloxbar.process_lifecycle import (  # noqa: E402
    DAEMON_MUTEX_NAME,
    DAEMON_STOP_EVENT_NAME,
    SingleInstanceGuard,
    WAIT_OBJECT_0,
    is_overlay_running,
    is_roblox_running,
    kernel32,
)


def _launch_overlay() -> None:
    exe = Path(sys.executable)
    pyw = exe.with_name("pythonw.exe")
    launcher = pyw if pyw.exists() else exe
    main_script = PROJECT_ROOT / "main.py"
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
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

    # Manual-reset event signaled when user disables auto-launch in BloxBar settings
    stop_event = kernel32.CreateEventW(None, True, False, DAEMON_STOP_EVENT_NAME)
    launched_for_current_session = False

    try:
        while True:
            roblox_up = is_roblox_running()
            if roblox_up:
                if not launched_for_current_session and not is_overlay_running():
                    try:
                        _launch_overlay()
                    except OSError:
                        pass
                    launched_for_current_session = True
            else:
                launched_for_current_session = False

            # Kernel sleep for 2000ms (0% CPU) — wakes immediately if stop_event is signaled
            if stop_event:
                res = kernel32.WaitForSingleObject(stop_event, 2000)
                if res == WAIT_OBJECT_0:
                    break
            else:
                import time
                time.sleep(2.0)
    finally:
        if stop_event:
            kernel32.CloseHandle(stop_event)
        guard.release()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
