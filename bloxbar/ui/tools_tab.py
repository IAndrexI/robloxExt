"""Tools & Settings tab: Auto-Clicker, Anti-AFK, docking mode, opacity, and global hotkeys."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..config import ConfigStore
from ..keybind_engine import KeybindEngine
from ..macro_engine import AntiAfkEngine, AutoClicker
from .. import process_lifecycle
from .keybinds_tab import format_key_label


class ToolsTab(QWidget):
    """Controls for Auto-Clicker, Anti-AFK, overlay docking, and global hotkeys."""

    settings_changed = Signal()
    _autoclick_ui_sig = Signal(bool)
    _antiafk_ui_sig = Signal(bool)
    _captured_hotkey = Signal(str, str)

    def __init__(
        self,
        store: ConfigStore,
        autoclicker: AutoClicker,
        antiafk: AntiAfkEngine,
        keybind_engine: KeybindEngine,
    ) -> None:
        super().__init__()
        self.store = store
        self.autoclicker = autoclicker
        self.antiafk = antiafk
        self.keybind_engine = keybind_engine

        self._autoclick_ui_sig.connect(self._update_autoclick_btn)
        self._antiafk_ui_sig.connect(self._update_antiafk_btn)
        self._captured_hotkey.connect(self._apply_captured_hotkey)

        self._build_ui()

    def on_autoclick_changed(self, active: bool) -> None:
        self._autoclick_ui_sig.emit(active)

    def on_antiafk_changed(self, active: bool) -> None:
        self._antiafk_ui_sig.emit(active)

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(6, 4, 6, 8)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        content = QWidget()
        root = QVBoxLayout(content)
        root.setContentsMargins(4, 2, 6, 4)
        root.setSpacing(8)

        s = self.store.settings

        # --- Auto-Clicker Card ---
        ac_card = QFrame()
        ac_card.setObjectName("Card")
        ac_lay = QVBoxLayout(ac_card)
        ac_lay.setContentsMargins(10, 8, 10, 8)
        ac_lay.setSpacing(6)

        ac_hdr = QHBoxLayout()
        t1 = QLabel("Auto-Clicker")
        t1.setObjectName("SectionTitle")
        ac_hdr.addWidget(t1)
        ac_hdr.addStretch(1)
        self.ac_toggle_btn = QPushButton("OFF")
        self.ac_toggle_btn.setFixedWidth(74)
        self.ac_toggle_btn.clicked.connect(lambda: self.autoclicker.toggle())
        ac_hdr.addWidget(self.ac_toggle_btn)
        ac_lay.addLayout(ac_hdr)

        cps_row = QHBoxLayout()
        self.cps_lbl = QLabel(f"Speed: {int(s.autoclick_cps)} CPS")
        cps_row.addWidget(self.cps_lbl)
        self.cps_slider = QSlider(Qt.Orientation.Horizontal)
        self.cps_slider.setRange(1, 40)
        self.cps_slider.setValue(int(s.autoclick_cps))
        self.cps_slider.valueChanged.connect(self._on_cps_changed)
        cps_row.addWidget(self.cps_slider, 1)
        ac_lay.addLayout(cps_row)

        ac_opts = QHBoxLayout()
        ac_opts.addWidget(QLabel("Button:"))
        self.ac_btn_combo = QComboBox()
        self.ac_btn_combo.addItem("Left", "left")
        self.ac_btn_combo.addItem("Right", "right")
        self.ac_btn_combo.setCurrentIndex(0 if s.autoclick_button == "left" else 1)
        self.ac_btn_combo.currentIndexChanged.connect(self._on_ac_opts_changed)
        ac_opts.addWidget(self.ac_btn_combo)

        ac_opts.addWidget(QLabel("Hotkey:"))
        self.ac_hotkey_btn = QPushButton(format_key_label(s.autoclick_hotkey))
        self.ac_hotkey_btn.clicked.connect(lambda: self._capture_hotkey("autoclick_hotkey", self.ac_hotkey_btn))
        ac_opts.addWidget(self.ac_hotkey_btn)

        self.ac_roblox_chk = QCheckBox("Roblox only")
        self.ac_roblox_chk.setChecked(s.autoclick_roblox_only)
        self.ac_roblox_chk.toggled.connect(self._on_ac_opts_changed)
        ac_opts.addWidget(self.ac_roblox_chk)
        ac_lay.addLayout(ac_opts)

        root.addWidget(ac_card)

        # --- Anti-AFK Card ---
        afk_card = QFrame()
        afk_card.setObjectName("Card")
        afk_lay = QVBoxLayout(afk_card)
        afk_lay.setContentsMargins(10, 8, 10, 8)
        afk_lay.setSpacing(6)

        afk_hdr = QHBoxLayout()
        t2 = QLabel("Anti-AFK Guard")
        t2.setObjectName("SectionTitle")
        afk_hdr.addWidget(t2)
        afk_hdr.addStretch(1)
        self.afk_toggle_btn = QPushButton("OFF")
        self.afk_toggle_btn.setFixedWidth(74)
        self.afk_toggle_btn.clicked.connect(lambda: self.antiafk.toggle())
        afk_hdr.addWidget(self.afk_toggle_btn)
        afk_lay.addLayout(afk_hdr)

        afk_opts = QHBoxLayout()
        afk_opts.addWidget(QLabel("Every:"))
        self.afk_interval = QSpinBox()
        self.afk_interval.setRange(20, 900)
        self.afk_interval.setSuffix(" s")
        self.afk_interval.setValue(s.antiafk_interval_sec)
        self.afk_interval.valueChanged.connect(self._on_afk_opts_changed)
        afk_opts.addWidget(self.afk_interval)

        afk_opts.addWidget(QLabel("Action:"))
        self.afk_action_combo = QComboBox()
        self.afk_action_combo.addItem("Jump (Space)", "jump")
        self.afk_action_combo.addItem("Micro Nudge (W/S)", "nudge")
        self.afk_action_combo.setCurrentIndex(0 if s.antiafk_action == "jump" else 1)
        self.afk_action_combo.currentIndexChanged.connect(self._on_afk_opts_changed)
        afk_opts.addWidget(self.afk_action_combo)

        self.afk_roblox_chk = QCheckBox("Roblox only")
        self.afk_roblox_chk.setChecked(s.antiafk_roblox_only)
        self.afk_roblox_chk.toggled.connect(self._on_afk_opts_changed)
        afk_opts.addWidget(self.afk_roblox_chk)
        afk_lay.addLayout(afk_opts)

        root.addWidget(afk_card)

        # --- Overlay & Hotkeys Card ---
        ov_card = QFrame()
        ov_card.setObjectName("Card")
        ov_lay = QVBoxLayout(ov_card)
        ov_lay.setContentsMargins(10, 8, 10, 8)
        ov_lay.setSpacing(6)

        t3 = QLabel("ProtuBlox & Roblox Attachment")
        t3.setObjectName("SectionTitle")
        ov_lay.addWidget(t3)

        self.dock_chk = QCheckBox("Attach bar to top of Roblox client window")
        self.dock_chk.setChecked(s.dock_to_roblox)
        self.dock_chk.toggled.connect(self._on_overlay_opts_changed)
        ov_lay.addWidget(self.dock_chk)

        self.roblox_only_vis_chk = QCheckBox("Only show bar while Roblox is active (native HUD mode)")
        self.roblox_only_vis_chk.setChecked(s.only_show_over_roblox)
        self.roblox_only_vis_chk.toggled.connect(self._on_overlay_opts_changed)
        ov_lay.addWidget(self.roblox_only_vis_chk)

        self.autolaunch_chk = QCheckBox("Auto-launch ProtuBlox whenever Roblox starts")
        self.autolaunch_chk.setChecked(
            s.auto_launch_with_roblox or process_lifecycle.get_autolaunch_registered()
        )
        self.autolaunch_chk.toggled.connect(self._on_autolaunch_toggled)
        ov_lay.addWidget(self.autolaunch_chk)

        self.autoclose_chk = QCheckBox("Auto-close ProtuBlox when Roblox closes")
        self.autoclose_chk.setChecked(s.auto_close_with_roblox)
        self.autoclose_chk.toggled.connect(self._on_overlay_opts_changed)
        ov_lay.addWidget(self.autoclose_chk)

        self.autosearch_chk = QCheckBox("Auto-search codes when joining a game")
        self.autosearch_chk.setChecked(s.auto_search_codes)
        self.autosearch_chk.toggled.connect(self._on_overlay_opts_changed)
        ov_lay.addWidget(self.autosearch_chk)

        self.enter_chk = QCheckBox("Auto-Type presses Enter after typing code")
        self.enter_chk.setChecked(s.autotype_press_enter)
        self.enter_chk.toggled.connect(self._on_overlay_opts_changed)
        ov_lay.addWidget(self.enter_chk)

        op_row = QHBoxLayout()
        self.op_lbl = QLabel(f"Opacity: {int(s.opacity * 100)}%")
        op_row.addWidget(self.op_lbl)
        self.op_slider = QSlider(Qt.Orientation.Horizontal)
        self.op_slider.setRange(55, 100)
        self.op_slider.setValue(int(s.opacity * 100))
        self.op_slider.valueChanged.connect(self._on_overlay_opts_changed)
        op_row.addWidget(self.op_slider, 1)
        ov_lay.addLayout(op_row)

        hk_row = QHBoxLayout()
        hk_row.addWidget(QLabel("Stop All:"))
        self.stop_hk_btn = QPushButton(format_key_label(s.emergency_stop_key))
        self.stop_hk_btn.clicked.connect(lambda: self._capture_hotkey("emergency_stop_key", self.stop_hk_btn))
        hk_row.addWidget(self.stop_hk_btn)

        hk_row.addWidget(QLabel("Toggle Menu:"))
        self.menu_hk_btn = QPushButton(format_key_label(s.toggle_menu_key))
        self.menu_hk_btn.clicked.connect(lambda: self._capture_hotkey("toggle_menu_key", self.menu_hk_btn))
        hk_row.addWidget(self.menu_hk_btn)
        ov_lay.addLayout(hk_row)

        root.addWidget(ov_card)
        root.addStretch(1)

        scroll.setWidget(content)
        outer.addWidget(scroll)

        self._update_autoclick_btn(self.autoclicker.active)
        self._update_antiafk_btn(self.antiafk.active)

    def _on_cps_changed(self, val: int) -> None:
        self.cps_lbl.setText(f"Speed: {val} CPS")
        self.store.settings.autoclick_cps = float(val)
        self.autoclicker.cps = float(val)
        self.store.save()

    def _on_ac_opts_changed(self) -> None:
        s = self.store.settings
        s.autoclick_button = self.ac_btn_combo.currentData()
        s.autoclick_roblox_only = self.ac_roblox_chk.isChecked()
        self.autoclicker.button = s.autoclick_button
        self.autoclicker.roblox_only = s.autoclick_roblox_only
        self.store.save()

    def _on_afk_opts_changed(self) -> None:
        s = self.store.settings
        s.antiafk_interval_sec = int(self.afk_interval.value())
        s.antiafk_action = self.afk_action_combo.currentData()
        s.antiafk_roblox_only = self.afk_roblox_chk.isChecked()
        self.antiafk.interval_sec = s.antiafk_interval_sec
        self.antiafk.action = s.antiafk_action
        self.antiafk.roblox_only = s.antiafk_roblox_only
        self.store.save()

    def _on_autolaunch_toggled(self, checked: bool) -> None:
        ok = process_lifecycle.set_autolaunch_enabled(checked)
        if not ok:
            self.autolaunch_chk.blockSignals(True)
            self.autolaunch_chk.setChecked(not checked)
            self.autolaunch_chk.blockSignals(False)
            return
        self.store.settings.auto_launch_with_roblox = checked
        self.store.save()
        self.settings_changed.emit()

    def _on_overlay_opts_changed(self) -> None:
        s = self.store.settings
        s.dock_to_roblox = self.dock_chk.isChecked()
        s.only_show_over_roblox = self.roblox_only_vis_chk.isChecked()
        s.auto_close_with_roblox = self.autoclose_chk.isChecked()
        s.auto_search_codes = self.autosearch_chk.isChecked()
        s.autotype_press_enter = self.enter_chk.isChecked()
        s.opacity = round(self.op_slider.value() / 100.0, 2)
        self.op_lbl.setText(f"Opacity: {int(s.opacity * 100)}%")
        self.store.save()
        self.settings_changed.emit()

    def _capture_hotkey(self, field_name: str, btn: QPushButton) -> None:
        btn.setText("Press key...")
        self.keybind_engine.start_capture(lambda tok: self._captured_hotkey.emit(field_name, tok))

    def _apply_captured_hotkey(self, field_name: str, token: str) -> None:
        setattr(self.store.settings, field_name, token)
        self.store.save()
        btn_map = {
            "autoclick_hotkey": self.ac_hotkey_btn,
            "emergency_stop_key": self.stop_hk_btn,
            "toggle_menu_key": self.menu_hk_btn,
        }
        if field_name in btn_map:
            btn_map[field_name].setText(format_key_label(token))
        self.settings_changed.emit()

    def _update_autoclick_btn(self, active: bool) -> None:
        self.ac_toggle_btn.setText("ON" if active else "OFF")
        self.ac_toggle_btn.setObjectName("SuccessBtn" if active else "")
        self.ac_toggle_btn.style().unpolish(self.ac_toggle_btn)
        self.ac_toggle_btn.style().polish(self.ac_toggle_btn)

    def _update_antiafk_btn(self, active: bool) -> None:
        self.afk_toggle_btn.setText("ON" if active else "OFF")
        self.afk_toggle_btn.setObjectName("SuccessBtn" if active else "")
        self.afk_toggle_btn.style().unpolish(self.afk_toggle_btn)
        self.afk_toggle_btn.style().polish(self.afk_toggle_btn)
        self.store.settings.antiafk_enabled = active
        self.store.save()
