"""Codes tab: auto-fetched Roblox game codes with TextBox+Redeem Auto-Fill, Copy, and Used toggle."""

from __future__ import annotations

import threading
import webbrowser

from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..code_autofill import CodeAutoFiller
from ..code_finder import CodeFinder, CodeSearchResult, GameCode
from ..config import ConfigStore
from ..roblox_watcher import RobloxGameInfo


_CHECK_ICON_PATH = str(Path(__file__).resolve().parent / "check.svg")


class CodeCard(QFrame):
    """Single active code card with manual Used toggle, Copy, and Auto-Fill."""

    def __init__(
        self,
        code_item: GameCode,
        used: bool,
        on_copy: callable,
        on_autofill: callable,
        on_toggle_used: callable,
    ) -> None:
        super().__init__()
        self.setObjectName("CodeCard")
        self.code_item = code_item
        self._used = used
        self._on_toggle_used = on_toggle_used

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 7, 10, 7)
        layout.setSpacing(4)

        top_row = QHBoxLayout()
        top_row.setSpacing(6)

        self.used_btn = QPushButton()
        self.used_btn.setObjectName("UsedToggleBtn")
        self.used_btn.setCheckable(True)
        self.used_btn.setChecked(used)
        self.used_btn.setFixedSize(84, 24)
        self.used_btn.setIconSize(QSize(12, 12))
        self.used_btn.setToolTip("Click to manually mark/unmark this code as Used")
        self.used_btn.clicked.connect(self._handle_used_click)
        top_row.addWidget(self.used_btn)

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

        self.fill_btn = QPushButton("Auto-Fill")
        self.fill_btn.setObjectName("PrimaryBtn")
        self.fill_btn.setFixedHeight(24)
        self.fill_btn.setToolTip(
            "Detects the code TextBox + Redeem button in Roblox, clicks the box, "
            "enters this code, clicks Redeem, and marks it Used."
        )
        self.fill_btn.clicked.connect(lambda: on_autofill(code_item.code, self))
        top_row.addWidget(self.fill_btn)

        layout.addLayout(top_row)

        bottom_row = QHBoxLayout()
        bottom_row.setContentsMargins(4, 0, 0, 0)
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
        self.set_used(used, notify=False)

    @property
    def is_used(self) -> bool:
        return self._used

    def set_used(self, used: bool, notify: bool = True) -> None:
        self._used = bool(used)
        self.used_btn.blockSignals(True)
        self.used_btn.setChecked(self._used)
        if self._used:
            self.used_btn.setIcon(QIcon(_CHECK_ICON_PATH))
            self.used_btn.setText("Used")
        else:
            self.used_btn.setIcon(QIcon())
            self.used_btn.setText("Mark Used")
        self.used_btn.blockSignals(False)

        self.setProperty("used", self._used)
        self.code_lbl.setProperty("used", self._used)
        self.used_btn.setProperty("used", self._used)
        for w in (self, self.code_lbl, self.used_btn):
            w.style().unpolish(w)
            w.style().polish(w)

        if notify:
            self._on_toggle_used(self.code_item.code, self._used)

    def _handle_used_click(self) -> None:
        self.set_used(self.used_btn.isChecked(), notify=True)

    def _handle_copy(self, on_copy: callable) -> None:
        on_copy(self.code_item.code)
        self.copy_btn.setText("Copied")
        QTimer.singleShot(1100, lambda: self.copy_btn.setText("Copy"))


class CodesTab(QWidget):
    """Displays active promo codes with Auto-Fill (TextBox + Redeem detection) and Used tracking."""

    search_finished = Signal(object)  # CodeSearchResult
    codes_count_changed = Signal(int)
    _sig_fill_status = Signal(str)
    _sig_code_filled = Signal(str)
    _sig_watch_stopped = Signal()
    _sig_single_fill_done = Signal(str, bool, str)

    def __init__(
        self,
        store: ConfigStore,
        finder: CodeFinder,
        autofiller: CodeAutoFiller | None = None,
    ) -> None:
        super().__init__()
        self.store = store
        self.finder = finder
        self.autofiller = autofiller or CodeAutoFiller()
        self._current_game: RobloxGameInfo | None = None
        self._current_game_key: str = ""
        self._searching = False
        self._cards_by_code: dict[str, CodeCard] = {}
        self._ordered_codes: list[str] = []

        self.search_finished.connect(self._render_results)
        self._sig_fill_status.connect(self._set_status)
        self._sig_code_filled.connect(self._mark_code_card_used)
        self._sig_watch_stopped.connect(self._on_watch_stopped)
        self._sig_single_fill_done.connect(self._on_single_fill_done)
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 6, 10, 10)
        root.setSpacing(8)

        # Manual search + refresh + Auto-Fill Watch bar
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

        self.watch_fill_btn = QPushButton("Auto-Fill: OFF")
        self.watch_fill_btn.setObjectName("IconBtn")
        self.watch_fill_btn.setToolTip(
            "When ON, watches Roblox for a code TextBox + Redeem button and "
            "automatically fills and redeems all unused codes."
        )
        self.watch_fill_btn.clicked.connect(self._toggle_autofill_watch)
        search_row.addWidget(self.watch_fill_btn)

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

    def _set_status(self, text: str) -> None:
        self.status_lbl.setText(text)

    def set_game(self, game: RobloxGameInfo, auto_search: bool = True) -> None:
        self._current_game = game
        self._current_game_key = game.game_key
        self.search_input.setText(game.name)
        if auto_search:
            self.start_search(game.name, game.description, force_refresh=False)

    def clear_game(self) -> None:
        """Reset Codes tab when the player leaves a Roblox game."""
        self._current_game = None
        self._current_game_key = ""
        self._searching = False
        self.search_btn.setEnabled(True)
        self.refresh_btn.setEnabled(True)
        if self.autofiller.is_watching:
            self.autofiller.stop_watch()
            self._on_watch_stopped()
        self.search_input.clear()
        self._clear_cards()
        self.scroll.hide()
        self.sources_lbl.setText("")
        self.status_lbl.setText("Waiting for Roblox game... Join any game or search above.")
        self.codes_count_changed.emit(0)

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
        if not self._current_game_key:
            self._current_game_key = self._current_game.game_key if self._current_game else q.lower()
        desc = self._current_game.description if self._current_game else ""
        self.start_search(q, desc, force_refresh=True)

    def start_search(self, game_name: str, description: str = "", force_refresh: bool = False) -> None:
        if self._searching:
            return
        if not self._current_game_key:
            self._current_game_key = game_name.strip().lower()
        self._searching = True
        self.search_btn.setEnabled(False)
        self.refresh_btn.setEnabled(False)
        self.status_lbl.setText(f"Searching active codes for \"{game_name}\"...")

        def _worker() -> None:
            res = self.finder.search(game_name, description=description, force_refresh=force_refresh)
            self.search_finished.emit(res)

        threading.Thread(target=_worker, name="CodeSearchWorker", daemon=True).start()

    def _clear_cards(self) -> None:
        self._cards_by_code.clear()
        self._ordered_codes.clear()
        while self.cards_layout.count() > 1:
            item = self.cards_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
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

        if not self._current_game_key:
            self._current_game_key = result.game_name.lower()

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
                f"Found {count} active code{'s' if count != 1 else ''} for {result.game_name}. "
                "Turn on Auto-Fill or click Auto-Fill when a code TextBox + Redeem button is visible."
            )

        for c in result.codes:
            used = self.store.is_code_used(self._current_game_key, c.code)
            card = CodeCard(
                code_item=c,
                used=used,
                on_copy=self._copy_code,
                on_autofill=self._autofill_single_code,
                on_toggle_used=self._toggle_used,
            )
            self._cards_by_code[c.code] = card
            self._ordered_codes.append(c.code)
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

    def _get_next_unused_code(self) -> str | None:
        for code in self._ordered_codes:
            if not self.store.is_code_used(self._current_game_key, code):
                return code
        return None

    def _mark_code_card_used(self, code: str) -> None:
        card = self._cards_by_code.get(code)
        if card is not None:
            card.set_used(True, notify=True)
        else:
            self._toggle_used(code, True)

    def _toggle_autofill_watch(self) -> None:
        if self.autofiller.is_watching:
            self.autofiller.stop_watch()
            self._on_watch_stopped()
            self.status_lbl.setText("Auto-Fill Watch stopped.")
            return

        if not self._ordered_codes:
            self.status_lbl.setText("Search for a game with codes first before enabling Auto-Fill Watch.")
            return

        if not self._get_next_unused_code():
            self.status_lbl.setText("All codes are already marked Used. Click '[x] Used' on any code to unmark it.")
            return

        self.watch_fill_btn.setText("Auto-Fill: ON")
        self.watch_fill_btn.setProperty("active", True)
        self.watch_fill_btn.style().unpolish(self.watch_fill_btn)
        self.watch_fill_btn.style().polish(self.watch_fill_btn)

        delay_sec = max(0.01, self.store.settings.autotype_delay_ms / 1000.0)
        press_enter = self.store.settings.autotype_press_enter
        self.autofiller.start_watch(
            get_next_unused_code=self._get_next_unused_code,
            on_code_filled=lambda code: self._sig_code_filled.emit(code),
            on_status=lambda msg: self._sig_fill_status.emit(msg),
            on_watch_stopped=lambda: self._sig_watch_stopped.emit(),
            delay_sec=delay_sec,
            press_enter=press_enter,
        )

    def _on_watch_stopped(self) -> None:
        self.watch_fill_btn.setText("Auto-Fill: OFF")
        self.watch_fill_btn.setProperty("active", False)
        self.watch_fill_btn.style().unpolish(self.watch_fill_btn)
        self.watch_fill_btn.style().polish(self.watch_fill_btn)

    def _autofill_single_code(self, code: str, card: CodeCard) -> None:
        card.fill_btn.setText("Scanning...")
        card.fill_btn.setEnabled(False)
        delay_sec = max(0.01, self.store.settings.autotype_delay_ms / 1000.0)
        press_enter = self.store.settings.autotype_press_enter

        def _worker() -> None:
            try:
                ui = self.autofiller.scan_roblox_for_code_ui()
                if ui is None:
                    self._sig_single_fill_done.emit(
                        code,
                        False,
                        f"No TextBox + Redeem button seen on Roblox screen (copied '{code}' to clipboard). Open the game's Codes dialog first.",
                    )
                    return
                self._sig_fill_status.emit(f"Found TextBox + '{ui.redeem_label}' — filling {code}...")
                self.autofiller.fill_and_redeem_code(
                    code,
                    ui,
                    delay_sec=delay_sec,
                    press_enter=press_enter,
                )
                self._sig_single_fill_done.emit(
                    code,
                    True,
                    f"Auto-filled '{code}' and clicked '{ui.redeem_label}'. Marked as Used.",
                )
            except Exception as exc:
                self._sig_single_fill_done.emit(code, False, f"Auto-Fill failed: {exc}")

        threading.Thread(target=_worker, name="SingleAutoFillWorker", daemon=True).start()

    def _on_single_fill_done(self, code: str, ok: bool, msg: str) -> None:
        card = self._cards_by_code.get(code)
        if card is not None:
            card.fill_btn.setText("Auto-Fill")
            card.fill_btn.setEnabled(True)
            if ok:
                card.set_used(True, notify=True)
            else:
                QApplication.clipboard().setText(code)
        self.status_lbl.setText(msg)

    def _toggle_used(self, code: str, used: bool) -> None:
        key = self._current_game_key or (self._current_game.game_key if self._current_game else "default")
        self._current_game_key = key
        self.store.mark_code_used(key, code, used)
