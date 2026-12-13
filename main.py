"""Entry point for BloxBar — Roblox expandable top-bar overlay."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from bloxbar.ui.overlay_window import BloxBarOverlay


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("BloxBar")
    app.setQuitOnLastWindowClosed(False)

    overlay = BloxBarOverlay()
    overlay.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
