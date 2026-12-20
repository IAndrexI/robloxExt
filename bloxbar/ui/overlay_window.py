"""Main frameless ProtuBlox overlay tightly attached to the top of the Roblox client."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QCursor, QFontMetrics, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QSystemTrayIcon,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..ai_agent import GameplayAIAgent
from ..ai_recorder import GameplayRecorder
from ..code_autofill import CodeAutoFiller
from ..code_finder import CodeFinder
from ..config import ConfigStore
from ..hf_vlm import SHARED_HF_VLM
from ..keybind_engine import KeybindEngine
from ..macro_engine import AntiAfkEngine, AutoClicker, MacroEngine
from .. import process_lifecycle
from ..roblox_watcher import RobloxGameInfo, RobloxLogWatcher
from .. import win32_input
from .ai_tab import AIAgentTab
from .codes_tab import CodesTab
from .keybinds_tab import KeybindsTab
from .macros_tab import MacrosTab
from .theme import DARK_STYLESHEET
from .tools_tab import ToolsTab


def _make_tray_icon() -> QIcon:
    pix = QPixmap(32, 32)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor("#2563EB"))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(2, 2, 28, 28, 8, 8)
    p.setBrush(QColor("#38BDF8"))
    p.drawRoundedRect(7, 9, 18, 14, 4, 4)
    p.end()
    return QIcon(pix)


class ProtuBloxOverlay(QWidget):
    """Expandable top-bar HUD tightly attached to the Roblox Player client."""

    _sig_game_joined = Signal(object)
    _sig_game_left = Signal()
    _sig_toggle_overlay = Signal()
    _sig_emergency_stop = Signal()
    _sig_autoclick_state = Signal(bool)
    _sig_antiafk_state = Signal(bool)
    _sig_macro_state = Signal(str)

    BAR_WIDTH = 590
    COLLAPSED_HEIGHT = 28
    MINI_WIDTH = 132
    MINI_HEIGHT = 23

    def __init__(self, auto_launched: bool = False) -> None:
        super().__init__()
        self.store = ConfigStore()
        self.code_finder = CodeFinder()
        self.code_autofiller = CodeAutoFiller()
        self._auto_launched = auto_launched
        self._roblox_seen_running = auto_launched or process_lifecycle.is_roblox_running()
        self._roblox_absent_ticks = 0
        self._expanded = False
        self._minimized_to_peek = False
        self._auto_peeked = False
        self._unfocused_ticks = 0
        self._drag_pos: QPoint | None = None
        self._user_dragged = False
        self._codes_count = 0
        self._binds_count = len(self.store.keybinds)

        # Engines
        self.macro_engine = MacroEngine(
            on_state_changed=lambda st: self._sig_macro_state.emit(st),
            on_record_count=lambda n: self.macros_tab.on_record_count(n),
            ignore_keys=lambda: {
                self.store.settings.emergency_stop_key.lower(),
                self.store.settings.toggle_menu_key.lower(),
            },
        )
        self.autoclicker = AutoClicker(
            on_state_changed=lambda active: self._sig_autoclick_state.emit(active)
        )
        self.autoclicker.interval_ms = self.store.settings.autoclick_interval_ms
        self.autoclicker.interval_max_ms = self.store.settings.autoclick_interval_max_ms
        self.autoclicker.use_range = self.store.settings.autoclick_use_range
        self.autoclicker.input_type = self.store.settings.autoclick_input_type
        self.autoclicker.cps = self.store.settings.autoclick_cps
        self.autoclicker.button = self.store.settings.autoclick_button
        self.autoclicker.roblox_only = self.store.settings.autoclick_roblox_only

        self.antiafk = AntiAfkEngine(
            on_state_changed=lambda active: self._sig_antiafk_state.emit(active),
            get_macro=lambda name: self.store.macros.get(name),
        )
        self.antiafk.interval_sec = self.store.settings.antiafk_interval_sec
        self.antiafk.action = self.store.settings.antiafk_action
        self.antiafk.macro_name = self.store.settings.antiafk_macro_name
        self.antiafk.roblox_only = self.store.settings.antiafk_roblox_only

        self.keybind_engine = KeybindEngine(
            store=self.store,
            on_emergency_stop=lambda: self._sig_emergency_stop.emit(),
            on_toggle_overlay=lambda: self._sig_toggle_overlay.emit(),
            on_toggle_autoclicker=lambda: self.autoclicker.toggle(),
            on_toggle_antiafk=lambda: self.antiafk.toggle(),
            on_run_macro=self._toggle_macro_by_name,
        )

        self.watcher = RobloxLogWatcher(
            on_game_joined=lambda info: self._sig_game_joined.emit(info),
            on_game_left=lambda: self._sig_game_left.emit(),
        )
        self.ai_recorder = GameplayRecorder(
            on_progress=lambda frames, elapsed: self.ai_tab.handle_rec_progress(frames, elapsed),
            on_finished=lambda stem, analysis: self.ai_tab.handle_rec_finished(stem, analysis),
            on_observation=lambda text: self.ai_tab.handle_rec_observation(text),
        )
        self.ai_agent = GameplayAIAgent(
            on_status=lambda msg: self.ai_tab.handle_agent_status(msg),
            on_state_changed=lambda running: self.ai_tab.handle_agent_state(running),
        )

        # Thread-safe signal bridges
        self._sig_game_joined.connect(self._handle_game_joined)
        self._sig_game_left.connect(self._handle_game_left)
        self._sig_toggle_overlay.connect(self.toggle_expanded)
        self._sig_emergency_stop.connect(self.emergency_stop_all)
        self._sig_autoclick_state.connect(self._handle_autoclick_state)
        self._sig_antiafk_state.connect(self._handle_antiafk_state)
        self._sig_macro_state.connect(self._handle_macro_state)

        self._setup_window()
        self._build_ui()
        self._setup_tray()

        # Start services
        self.keybind_engine.start()
        self.watcher.start()
        if self.store.settings.antiafk_enabled:
            self.antiafk.start()

        # Register & keep auto-launch watcher alive when enabled
        if self.store.settings.auto_launch_with_roblox:
            if not process_lifecycle.get_autolaunch_registered():
                process_lifecycle.set_autolaunch_enabled(True)
            else:
                process_lifecycle.start_watcher_daemon()

        # Smooth 40ms (25 FPS) Roblox window attachment & visibility tracker
        self._dock_timer = QTimer(self)
        self._dock_timer.setInterval(40)
        self._dock_timer.timeout.connect(self._sync_dock_position)
        self._dock_timer.start()
        self._sync_dock_position(force_default=True)

        # Auto-close timer once Roblox is fully closed (4.5s grace survives updates/server hops)
        self._lifecycle_timer = QTimer(self)
        self._lifecycle_timer.setInterval(1500)
        self._lifecycle_timer.timeout.connect(self._check_roblox_lifecycle)
        self._lifecycle_timer.start()

    def _setup_window(self) -> None:
        self.setWindowTitle("ProtuBlox")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowOpacity(self.store.settings.opacity)
        self.setStyleSheet(DARK_STYLESHEET)

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        self.root_frame = QFrame()
        self.root_frame.setObjectName("RootFrame")
        self.root_frame.setProperty("collapsed", True)
        root_lay = QVBoxLayout(self.root_frame)
        root_lay.setContentsMargins(0, 0, 0, 0)
        root_lay.setSpacing(0)

        # --- Always-Present Mini Peek Handle (shown when Hidden so you can reopen anytime) ---
        self.mini_bar = QFrame()
        self.mini_bar.setObjectName("MiniPeekBar")
        self.mini_bar.setFixedHeight(self.MINI_HEIGHT)
        mini_lay = QHBoxLayout(self.mini_bar)
        mini_lay.setContentsMargins(8, 1, 5, 2)
        mini_lay.setSpacing(5)

        mini_lbl = QLabel("ProtuBlox")
        mini_lbl.setObjectName("BrandLabel")
        mini_lbl.setCursor(Qt.CursorShape.OpenHandCursor)
        mini_lay.addWidget(mini_lbl)

        self.mini_open_btn = QPushButton("Open")
        self.mini_open_btn.setObjectName("MiniOpenBtn")
        self.mini_open_btn.setFixedHeight(17)
        self.mini_open_btn.setToolTip("Restore ProtuBlox bar (or press F9)")
        self.mini_open_btn.clicked.connect(self.restore_from_peek)
        mini_lay.addWidget(self.mini_open_btn)

        self.mini_bar.hide()
        root_lay.addWidget(self.mini_bar)

        # --- Compact Top Pill Bar (flush inside Roblox title bar, clean text controls) ---
        self.top_bar = QFrame()
        self.top_bar.setObjectName("TopPillBar")
        self.top_bar.setFixedHeight(self.COLLAPSED_HEIGHT)
        self.top_bar.setProperty("collapsed", True)

        bar_lay = QHBoxLayout(self.top_bar)
        bar_lay.setContentsMargins(8, 2, 6, 3)
        bar_lay.setSpacing(4)

        self.brand_lbl = QLabel("ProtuBlox")
        self.brand_lbl.setObjectName("BrandLabel")
        bar_lay.addWidget(self.brand_lbl)

        self.game_badge = QLabel("Waiting for game...")
        self.game_badge.setObjectName("GameBadge")
        self.game_badge.setMaximumWidth(142)
        bar_lay.addWidget(self.game_badge)

        self.codes_pill_btn = QPushButton("Codes")
        self.codes_pill_btn.setObjectName("CodesPillBtn")
        self.codes_pill_btn.setFixedHeight(20)
        self.codes_pill_btn.setToolTip("Open Codes tab")
        self.codes_pill_btn.clicked.connect(lambda: self.open_tab(0))
        bar_lay.addWidget(self.codes_pill_btn)

        bar_lay.addStretch(1)

        self.quick_afk_btn = QPushButton("AFK")
        self.quick_afk_btn.setObjectName("IconBtn")
        self.quick_afk_btn.setFixedHeight(20)
        self.quick_afk_btn.setToolTip("Toggle Anti-AFK")
        self.quick_afk_btn.clicked.connect(lambda: self.antiafk.toggle())
        bar_lay.addWidget(self.quick_afk_btn)

        self.quick_macro_btn = QPushButton("Macros")
        self.quick_macro_btn.setObjectName("IconBtn")
        self.quick_macro_btn.setFixedHeight(20)
        self.quick_macro_btn.setToolTip("Open Macros & Auto-Clicker/Keyer tab")
        self.quick_macro_btn.clicked.connect(lambda: self.open_tab(1))
        bar_lay.addWidget(self.quick_macro_btn)

        ai_icon = QIcon(str(Path(__file__).resolve().parent / "ai_logo.svg"))
        self.quick_ai_btn = QPushButton("")
        self.quick_ai_btn.setIcon(ai_icon)
        self.quick_ai_btn.setIconSize(QSize(14, 14))
        self.quick_ai_btn.setObjectName("IconBtn")
        self.quick_ai_btn.setFixedHeight(20)
        self.quick_ai_btn.setToolTip("Open AI Agent tab")
        self.quick_ai_btn.clicked.connect(lambda: self.open_tab(3))
        bar_lay.addWidget(self.quick_ai_btn)

        self.expand_btn = QPushButton("Menu")
        self.expand_btn.setObjectName("TopMenuBtn")
        self.expand_btn.setFixedHeight(20)
        self.expand_btn.setToolTip("Expand / Collapse ProtuBlox menu (F9)")
        self.expand_btn.clicked.connect(self.toggle_expanded)
        bar_lay.addWidget(self.expand_btn)

        self.close_btn = QPushButton("Hide")
        self.close_btn.setObjectName("CloseBtn")
        self.close_btn.setFixedHeight(20)
        self.close_btn.setToolTip("Shrink to a tiny always-visible ProtuBlox tab (click Open or press F9 anytime)")
        self.close_btn.clicked.connect(self.minimize_to_peek)
        bar_lay.addWidget(self.close_btn)

        root_lay.addWidget(self.top_bar)

        # --- Expandable Drawer ---
        self.drawer = QWidget()
        drawer_lay = QVBoxLayout(self.drawer)
        drawer_lay.setContentsMargins(4, 2, 4, 4)
        drawer_lay.setSpacing(0)

        self.tabs = QTabWidget()
        self.codes_tab = CodesTab(self.store, self.code_finder, self.code_autofiller)
        self.macros_tab = MacrosTab(self.store, self.macro_engine, self.autoclicker, self.keybind_engine)
        self.keybinds_tab = KeybindsTab(self.store, self.keybind_engine)
        self.ai_tab = AIAgentTab(self.store, self.ai_recorder, self.ai_agent)
        self.tools_tab = ToolsTab(
            self.store, self.antiafk, self.keybind_engine
        )

        self.codes_tab.codes_count_changed.connect(self._update_codes_badge)
        self.macros_tab.macros_updated.connect(self.keybinds_tab.refresh_macros_dropdown)
        self.macros_tab.macros_updated.connect(self.tools_tab.refresh_macros_dropdown)
        self.keybinds_tab.binds_count_changed.connect(self._update_binds_count)
        self.ai_tab.ai_activity_changed.connect(self._handle_ai_activity)
        self.tools_tab.settings_changed.connect(self._apply_settings)
        self.tabs.currentChanged.connect(lambda _idx: self._update_window_size())

        self.tabs.addTab(self.codes_tab, "Codes")
        self.tabs.addTab(self.macros_tab, "Macros")
        self.tabs.addTab(self.keybinds_tab, "Keybinds")
        self.tabs.addTab(self.ai_tab, ai_icon, "")
        self.tabs.setTabToolTip(3, "AI Agent")
        self.tabs.addTab(self.tools_tab, "Settings")

        drawer_lay.addWidget(self.tabs)
        self.drawer.hide()
        root_lay.addWidget(self.drawer, 1)

        outer.addWidget(self.root_frame)
        self.setFixedSize(self.BAR_WIDTH, self.COLLAPSED_HEIGHT)

    def _setup_tray(self) -> None:
        self.tray = QSystemTrayIcon(_make_tray_icon(), self)
        self.tray.setToolTip("ProtuBlox — Roblox Codes, Macros, Keybinds & AI")
        menu = QMenu()
        show_act = QAction("Show / Toggle ProtuBlox", self)
        show_act.triggered.connect(self._tray_show)
        menu.addAction(show_act)

        stop_act = QAction("Emergency Stop All (F8)", self)
        stop_act.triggered.connect(self.emergency_stop_all)
        menu.addAction(stop_act)

        menu.addSeparator()
        quit_act = QAction("Quit ProtuBlox", self)
        quit_act.triggered.connect(lambda: self.shutdown_and_quit(manual=True))
        menu.addAction(quit_act)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(
            lambda reason: self._tray_show()
            if reason == QSystemTrayIcon.ActivationReason.Trigger
            else None
        )
        self.tray.show()

    def minimize_to_peek(self) -> None:
        """Shrink to the tiny always-present ProtuBlox handle instead of vanishing."""
        self._minimized_to_peek = True
        self._expanded = False
        self.root_frame.setProperty("collapsed", True)
        self.root_frame.style().unpolish(self.root_frame)
        self.root_frame.style().polish(self.root_frame)
        self.drawer.hide()
        self.top_bar.hide()
        self.mini_bar.show()
        self.expand_btn.setText("Menu")
        self.setWindowOpacity(max(0.75, self.store.settings.opacity * 0.92))
        self._update_window_size()
        if not self.isVisible():
            self.show()
        self.raise_()

    def restore_from_peek(self) -> None:
        """Restore the full ProtuBlox top bar from the mini peek handle."""
        self._minimized_to_peek = False
        self._auto_peeked = False
        self.mini_bar.hide()
        self.top_bar.show()
        self.setWindowOpacity(self.store.settings.opacity)
        self._update_window_size()
        if not self.isVisible():
            self.show()
        self.raise_()

    def _tray_show(self) -> None:
        self.restore_from_peek()

    def open_tab(self, index: int) -> None:
        if self._minimized_to_peek or self._auto_peeked:
            self.restore_from_peek()
        if not self.isVisible():
            self.show()
        self.tabs.setCurrentIndex(index)
        if not self._expanded:
            self.set_expanded(True)
        else:
            self._update_window_size()

    def toggle_expanded(self) -> None:
        if self._minimized_to_peek or self._auto_peeked or not self.isVisible():
            self.restore_from_peek()
            self.set_expanded(True)
            return
        self.set_expanded(not self._expanded)

    def _compute_expanded_height(self) -> int:
        idx = self.tabs.currentIndex()
        if idx == 0:  # Codes tab: stay compact when no codes (or few codes) are present
            if self._codes_count <= 0:
                return 178
            return min(460, 172 + self._codes_count * 72)
        if idx == 1:  # Macros
            return 415
        if idx == 2:  # Keybinds
            if self._binds_count <= 0:
                return 255
            return min(410, 235 + self._binds_count * 44)
        if idx == 3:  # AI Agent
            return 470
        return 450  # Settings

    def _update_window_size(self) -> None:
        if self._minimized_to_peek or self._auto_peeked:
            target_w, target_h = self.MINI_WIDTH, self.MINI_HEIGHT
        elif not self._expanded:
            target_w, target_h = self.BAR_WIDTH, self.COLLAPSED_HEIGHT
        else:
            target_w, target_h = self.BAR_WIDTH, self._compute_expanded_height()
        if self.width() != target_w or self.height() != target_h:
            self.setFixedSize(target_w, target_h)
            self._sync_dock_position()

    def set_expanded(self, expanded: bool) -> None:
        self._expanded = expanded
        self.top_bar.setProperty("collapsed", not expanded)
        self.root_frame.setProperty("collapsed", not expanded)
        for w in (self.top_bar, self.root_frame):
            w.style().unpolish(w)
            w.style().polish(w)

        if expanded:
            self.drawer.show()
            self.expand_btn.setText("Close")
        else:
            self.drawer.hide()
            self.expand_btn.setText("Menu")
        self._update_window_size()

    def _is_self_foreground(self) -> bool:
        if QApplication.activePopupWidget() is not None:
            return True
        if self.isActiveWindow() or win32_input.get_foreground_pid() == os.getpid():
            return True
        if self.isVisible() and self.frameGeometry().contains(QCursor.pos()):
            return True
        return False

    def _sync_dock_position(self, force_default: bool = False) -> None:
        if self._drag_pos is not None:
            return

        win = win32_input.find_roblox_window()
        roblox_running = process_lifecycle.is_roblox_running()

        # Bind strictly to Roblox with 240ms focus debounce + mouse/popup guard so clicking
        # on ProtuBlox NEVER flickers or hides it, while Alt-Tab / minimize hides cleanly!
        if self.store.settings.only_show_over_roblox and roblox_running:
            if win is None:
                # Roblox is minimized -> hide immediately
                self._unfocused_ticks = 0
                if self.isVisible():
                    self.hide()
                return
            tabbed_in = win32_input.is_roblox_foreground() or self._is_self_foreground()
            if tabbed_in:
                self._unfocused_ticks = 0
                if not self.isVisible():
                    self.show()
                    self.raise_()
            else:
                self._unfocused_ticks += 1
                if self._unfocused_ticks >= 6:
                    if self.isVisible():
                        self.hide()
                    return
        else:
            self._unfocused_ticks = 0
            if not self.isVisible():
                self.show()

        if self.store.settings.dock_to_roblox and win is not None:
            # Always locked flush to the Roblox top title bar (no accidental detachment)
            scr = self.screen() or QApplication.primaryScreen()
            dpr = scr.devicePixelRatio() if scr else 1.0
            dpr = dpr if dpr > 0 else 1.0
            log_left = int(round(win.left / dpr))
            log_top = int(round(win.top / dpr))
            log_width = int(round(win.width / dpr))

            x = log_left + max(0, (log_width - self.width()) // 2)
            y = max(0, log_top)
            if self.x() != x or self.y() != y:
                self.move(x, y)
            return

        if force_default:
            screen = QApplication.primaryScreen()
            if screen:
                geo = screen.availableGeometry()
                sx = self.store.settings.overlay_x
                sy = self.store.settings.overlay_y
                if sx is not None and sy is not None and not self.store.settings.dock_to_roblox:
                    self.move(sx, sy)
                else:
                    self.move(geo.left() + (geo.width() - self.width()) // 2, geo.top())

    def _apply_settings(self) -> None:
        if not self._minimized_to_peek:
            self.setWindowOpacity(self.store.settings.opacity)
        if self.store.settings.dock_to_roblox:
            self._user_dragged = False
        self._sync_dock_position()

    def _handle_game_joined(self, info: RobloxGameInfo) -> None:
        fm = QFontMetrics(self.game_badge.font())
        elided = fm.elidedText(info.name, Qt.TextElideMode.ElideRight, 126)
        self.game_badge.setText(elided)
        self.game_badge.setToolTip(f"{info.name} (Place {info.place_id})")
        self.codes_pill_btn.setText("Searching...")
        self._codes_count = 0
        self._update_window_size()
        self.codes_tab.set_game(info, auto_search=self.store.settings.auto_search_codes)
        self.ai_tab.set_current_game_name(info.name)

    def _handle_game_left(self) -> None:
        self.game_badge.setText("Waiting for game...")
        self.game_badge.setToolTip("")
        self.codes_pill_btn.setText("Codes")
        self._codes_count = 0
        self.codes_tab.clear_game()
        self.ai_tab.set_current_game_name("Roblox Game")
        self._update_window_size()

    def _update_codes_badge(self, count: int) -> None:
        self._codes_count = count
        self.codes_pill_btn.setText(f"Codes ({count})" if count else "No Codes")
        self._update_window_size()

    def _update_binds_count(self, count: int) -> None:
        self._binds_count = count
        self._update_window_size()

    def _set_btn_state(self, btn: QPushButton, active: bool = False, warn: bool = False) -> None:
        btn.setProperty("active", active)
        btn.setProperty("warn", warn)
        btn.style().unpolish(btn)
        btn.style().polish(btn)

    def _refresh_macro_pill_state(self) -> None:
        if self.macro_engine.is_recording:
            self.quick_macro_btn.setText("REC")
            self._set_btn_state(self.quick_macro_btn, warn=True)
        elif self.macro_engine.is_playing or self.autoclicker.active:
            self.quick_macro_btn.setText("Macros ON")
            self._set_btn_state(self.quick_macro_btn, active=True)
        else:
            self.quick_macro_btn.setText("Macros")
            self._set_btn_state(self.quick_macro_btn)

    def _handle_autoclick_state(self, active: bool) -> None:
        self.macros_tab.on_autoclick_changed(active)
        self._refresh_macro_pill_state()

    def _handle_antiafk_state(self, active: bool) -> None:
        self.quick_afk_btn.setText("AFK ON" if active else "AFK")
        self._set_btn_state(self.quick_afk_btn, active=active)
        self.tools_tab.on_antiafk_changed(active)

    def _handle_macro_state(self, status: str) -> None:
        self.macros_tab.on_engine_state(status)
        self._refresh_macro_pill_state()

    def _handle_ai_activity(self, state: str) -> None:
        if state == "watching":
            self.quick_ai_btn.setText("REC")
            self._set_btn_state(self.quick_ai_btn, warn=True)
        elif state == "running":
            self.quick_ai_btn.setText("ON")
            self._set_btn_state(self.quick_ai_btn, active=True)
        elif state == "training":
            self.quick_ai_btn.setText("GPU")
            self._set_btn_state(self.quick_ai_btn, active=True)
        else:
            self.quick_ai_btn.setText("")
            self._set_btn_state(self.quick_ai_btn)

    def _check_roblox_lifecycle(self) -> None:
        if process_lifecycle.is_roblox_running():
            self._roblox_seen_running = True
            self._roblox_absent_ticks = 0
            return
        # Stay open while Roblox updater/launcher is mid-transition
        if not process_lifecycle.is_roblox_fully_closed():
            self._roblox_absent_ticks = 0
            return
        if self._roblox_seen_running and (
            self.store.settings.auto_close_with_roblox or self._auto_launched
        ):
            self._roblox_absent_ticks += 1
            # 3 ticks * 1.5s = 4.5s after Roblox is completely closed -> exit cleanly
            if self._roblox_absent_ticks >= 3:
                self.shutdown_and_quit(manual=False)

    def _toggle_macro_by_name(self, name: str) -> None:
        if self.macro_engine.is_playing and self.macro_engine.playing_name == name:
            self.macro_engine.stop_playback()
            return
        macro = self.store.macros.get(name)
        if macro:
            self.macro_engine.play_macro(macro)

    def emergency_stop_all(self) -> None:
        self.code_autofiller.stop_watch()
        if self.macro_engine.is_recording:
            self.macro_engine.stop_recording()
        self.macro_engine.stop_playback()
        self.autoclicker.stop()
        if self.ai_recorder.is_recording:
            self.ai_recorder.stop()
        if self.ai_agent.is_running:
            self.ai_agent.stop()

    def mousePressEvent(self, event) -> None:  # type: ignore[override]
        # Lock to top bar when attached to Roblox; only allow dragging when unattached in Settings
        if (
            not self.store.settings.dock_to_roblox
            and event.button() == Qt.MouseButton.LeftButton
            and event.position().y() <= self.COLLAPSED_HEIGHT
        ):
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # type: ignore[override]
        if self._drag_pos is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self._user_dragged = True
            new_pos = event.globalPosition().toPoint() - self._drag_pos
            self.move(new_pos)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if self._drag_pos is not None:
            self._drag_pos = None
            if self._user_dragged:
                self.store.settings.overlay_x = self.x()
                self.store.settings.overlay_y = self.y()
                self.store.save()
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # type: ignore[override]
        if self._minimized_to_peek or self._auto_peeked:
            self.restore_from_peek()
            event.accept()
            return
        if event.position().y() <= self.COLLAPSED_HEIGHT:
            self.toggle_expanded()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def shutdown_and_quit(self, manual: bool = False) -> None:
        self._dock_timer.stop()
        self._lifecycle_timer.stop()
        self.hide()
        if manual:
            process_lifecycle.signal_manual_quit()
        self.emergency_stop_all()
        self.antiafk.stop()
        self.keybind_engine.stop()
        self.watcher.stop()
        SHARED_HF_VLM.unload()
        self.tray.hide()
        self.close()
        QApplication.quit()


# Backwards-compatible alias
BloxBarOverlay = ProtuBloxOverlay
