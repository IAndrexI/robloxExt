"""Codes tab: auto-fetched Roblox game codes with Copy, Auto-Type, and Used tracking."""

from __future__ import annotations

import threading
import time
import webbrowser

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..code_finder import CodeFinder, CodeSearchResult, GameCode
from ..config import ConfigStore
from ..roblox_watcher import RobloxGameInfo
from .. import win32_input


class CodeCard(QFrame):
    """Single active code card with Copy, Auto-Type, and Redeemed checkbox."""

    def __init__(
        self,
        code_item: GameCode,
        used: bool,
        on_copy: callable,
        on_autotype: callable,
        on_toggle_used: callable,
    ) -> None:
        super().__init__()
        self.setObjectName("CodeCard")
        self.code_item = code_item
        self._on_toggle_used = on_toggle_used

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 7, 10, 7)
        layout.setSpacing(4)

        top_row = QHBoxLayout()
        top_row.setSpacing(6)

        self.used_chk = QCheckBox()
        self.used_chk.setChecked(used)
        self.used_chk.setToolTip("Mark code as redeemed")
        self.used_chk.toggled.connect(self._handle_used)
        top_row.addWidget(self.used_chk)

        self.code_lbl = QLabel(code_item.code)
        self.code_lbl.setObjectName("CodeText")
        self.code_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        top_row.addWidget(self.code_lbl)

        if code_item.is_new:
            badge = QLabel("NEW")
            badge.setObjectName("NewBadge")
            top_row.addWidget(badge)

        top_row.addStretch(1)

        self.copy_btn = QPushButton("Copy")
        self.copy_btn.setFixedHeight(24)
        self.copy_btn.clicked.connect(lambda: self._handle_copy(on_copy))
        top_row.addWidget(self.copy_btn)

        self.type_btn = QPushButton("Auto-Type")
        self.type_btn.setObjectName("PrimaryBtn")
        self.type_btn.setFixedHeight(24)
        self.type_btn.setToolTip(
            "Focuses Roblox and types this code automatically.\n"
            "Click inside the game's code input box first!"
        )
        self.type_btn.clicked.connect(lambda: on_autotype(code_item.code, self))
        top_row.addWidget(self.type_btn)

        layout.addLayout(top_row)

        bottom_row = QHBoxLayout()
        bottom_row.setContentsMargins(22, 0, 0, 0)
        reward_text = code_item.reward or "In-game reward"
        reward_lbl = QLabel(reward_text)
        reward_lbl.setObjectName("MutedLabel")
        reward_lbl.setWordWrap(True)
        bottom_row.addWidget(reward_lbl, 1)

        if code_item.source:
            src_lbl = QLabel(code_item.source)
            src_lbl.setObjectName("MutedLabel")
            src_lbl.setStyleSheet("color: #64748B; font-size: 10px;")
            bottom_row.addWidget(src_lbl)

        layout.addLayout(bottom_row)
        self._apply_used_style(used)

    def _apply_used_style(self, used: bool) -> None:
        self.setProperty("used", used)
        self.code_lbl.setProperty("used", used)
        self.style().unpolish(self)
        self.style().polish(self)
        self.code_lbl.style().unpolish(self.code_lbl)
        self.code_lbl.style().polish(self.code_lbl)

    def _handle_used(self, checked: bool) -> None:
        self._apply_used_style(checked)
        self._on_toggle_used(self.code_item.code, checked)

    def _handle_copy(self, on_copy: callable) -> None:
        on_copy(self.code_item.code)
        self.copy_btn.setText("Copied!")
        QTimer.singleShot(1100, lambda: self.copy_btn.setText("Copy"))


class CodesTab(QWidget):
    """Displays active promo codes for the current Roblox game or a manual search."""

    search_finished = Signal(object)  # CodeSearchResult
    codes_count_changed = Signal(int)

    def __init__(self, store: ConfigStore, finder: CodeFinder) -> None:
        super().__init__()
        self.store = store
        self.finder = finder
        self._current_game: RobloxGameInfo | None = None
        self._current_game_key: str = ""
        self._searching = False

        self.search_finished.connect(self._render_results)
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 6, 10, 10)
        root.setSpacing(8)

        # Manual search + refresh bar
        search_row = QHBoxLayout()
        search_row.setSpacing(6)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search codes for any Roblox game...")
        self.search_input.returnPressed.connect(self._on_manual_search)
        search_row.addWidget(self.search_input, 1)

        self.search_btn = QPushButton("Search")
        self.search_btn.setObjectName("PrimaryBtn")
        self.search_btn.clicked.connect(self._on_manual_search)
        search_row.addWidget(self.search_btn)

        self.refresh_btn = QPushButton("Refresh")
        self.refresh_btn.setToolTip("Force refresh codes")
        self.refresh_btn.clicked.connect(self._on_force_refresh)
        search_row.addWidget(self.refresh_btn)

        root.addLayout(search_row)

        # Status banner
        self.status_lbl = QLabel("Join any Roblox game or type a game name above to find codes.")
        self.status_lbl.setObjectName("MutedLabel")
        self.status_lbl.setWordWrap(True)
        root.addWidget(self.status_lbl)

        # Scrollable code cards (hidden when 0 codes so the drawer stays compact)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.cards_container = QWidget()
        self.cards_layout = QVBoxLayout(self.cards_container)
        self.cards_layout.setContentsMargins(0, 0, 4, 0)
        self.cards_layout.setSpacing(6)
        self.cards_layout.addStretch(1)
        self.scroll.setWidget(self.cards_container)
        self.scroll.hide()
        root.addWidget(self.scroll, 1)

        # Footer source links
        self.sources_row = QHBoxLayout()
        self.sources_row.setSpacing(6)
        self.sources_lbl = QLabel("")
        self.sources_lbl.setObjectName("MutedLabel")
        self.sources_row.addWidget(self.sources_lbl)
        self.sources_row.addStretch(1)
        root.addLayout(self.sources_row)

    def set_game(self, game: RobloxGameInfo, auto_search: bool = True) -> None:
        self._current_game = game
        self._current_game_key = game.game_key
        self.search_input.setText(game.name)
        if auto_search:
            self.start_search(game.name, game.description, force_refresh=False)

    def _on_manual_search(self) -> None:
        q = self.search_input.text().strip()
        if not q:
            return
        desc = ""
        if self._current_game and self._current_game.name.lower() == q.lower():
            desc = self._current_game.description
            self._current_game_key = self._current_game.game_key
        else:
            self._current_game_key = q.lower()
        self.start_search(q, desc, force_refresh=False)

    def _on_force_refresh(self) -> None:
        q = self.search_input.text().strip()
        if not q and self._current_game:
            q = self._current_game.name
        if not q:
            return
        desc = self._current_game.description if self._current_game else ""
        self.start_search(q, desc, force_refresh=True)

    def start_search(self, game_name: str, description: str = "", force_refresh: bool = False) -> None:
        if self._searching:
            return
        self._searching = True
        self.search_btn.setEnabled(False)
        self.refresh_btn.setEnabled(False)
        self.status_lbl.setText(f"Searching active codes for \"{game_name}\"...")

        def _worker() -> None:
            res = self.finder.search(game_name, description=description, force_refresh=force_refresh)
            self.search_finished.emit(res)

        threading.Thread(target=_worker, name="CodeSearchWorker", daemon=True).start()

    def _clear_cards(self) -> None:
        while self.cards_layout.count() > 1:
            item = self.cards_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        # Clear source buttons except first label & trailing stretch
        while self.sources_row.count() > 2:
            item = self.sources_row.takeAt(1)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _render_results(self, result: CodeSearchResult) -> None:
        self._searching = False
        self.search_btn.setEnabled(True)
        self.refresh_btn.setEnabled(True)
        self._clear_cards()

        count = len(result.codes)
        self.codes_count_changed.emit(count)

        if count == 0:
            self.scroll.hide()
            self.status_lbl.setText(
                f"No active codes found for \"{result.game_name}\". "
                "Try another game name above or check back later."
            )
        else:
            self.scroll.show()
            self.status_lbl.setText(
                f"Found {count} active code{'s' if count != 1 else ''} for {result.game_name} "
                "(click the code input box in Roblox before pressing Auto-Type)."
            )

        for c in result.codes:
            used = self.store.is_code_used(self._current_game_key, c.code)
            card = CodeCard(
                code_item=c,
                used=used,
                on_copy=self._copy_code,
                on_autotype=self._autotype_code,
                on_toggle_used=self._toggle_used,
            )
            self.cards_layout.insertWidget(self.cards_layout.count() - 1, card)

        if result.sources:
            self.sources_lbl.setText("Sources:")
            for idx, (title, url) in enumerate(result.sources[:3]):
                short = url.split("//", 1)[-1].split("/", 1)[0].replace("www.", "")
                btn = QPushButton(short)
                btn.setFixedHeight(22)
                btn.setToolTip(title)
                btn.clicked.connect(lambda _checked=False, u=url: webbrowser.open(u))
                self.sources_row.insertWidget(1 + idx, btn)
        else:
            self.sources_lbl.setText("")

    def _copy_code(self, code: str) -> None:
        QApplication.clipboard().setText(code)

    def _autotype_code(self, code: str, card: CodeCard) -> None:
        card.type_btn.setText("Typing...")
        card.type_btn.setEnabled(False)
        delay_sec = max(0.005, self.store.settings.autotype_delay_ms / 1000.0)
        press_enter = self.store.settings.autotype_press_enter

        def _worker() -> None:
            win32_input.focus_roblox_window()
            time.sleep(0.22)
            win32_input.type_text(code, delay_sec=delay_sec, press_enter=press_enter)

        threading.Thread(target=_worker, name="AutoTypeWorker", daemon=True).start()

        def _done() -> None:
            card.type_btn.setText("Auto-Type")
            card.type_btn.setEnabled(True)
            card.used_chk.setChecked(True)

        QTimer.singleShot(int(350 + len(code) * (delay_sec * 1000 + 15)), _done)

    def _toggle_used(self, code: str, used: bool) -> None:
        if self._current_game_key:
            self.store.mark_code_used(self._current_game_key, code, used)
