"""Entry point for BloxBar — Roblox expandable top-bar overlay."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from bloxbar.process_lifecycle import OVERLAY_MUTEX_NAME, SingleInstanceGuard
from bloxbar.ui.overlay_window import BloxBarOverlay


def main() -> int:
    guard = SingleInstanceGuard(OVERLAY_MUTEX_NAME)
    if not guard.acquire():
        # Another BloxBar instance is already running
        return 0

    auto_launched = "--auto-launched" in sys.argv
    app = QApplication(sys.argv)
    app.setApplicationName("BloxBar")
    app.setQuitOnLastWindowClosed(False)

    overlay = BloxBarOverlay(auto_launched=auto_launched)
    overlay.show()
    try:
        return app.exec()
    finally:
        guard.release()


if __name__ == "__main__":
    raise SystemExit(main())
