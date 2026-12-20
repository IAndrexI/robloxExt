"""Macros tab: merged 1ms Auto-Clicker/Keyer + Macro Recorder, Looper, and Playback."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..config import ConfigStore, MacroData
from ..keybind_engine import KeybindEngine
from ..macro_engine import AutoClicker, MacroEngine
from .keybinds_tab import format_key_label


class MacrosTab(QWidget):
    """Merged Auto-Clicker / Auto-Keyer (down to 1 ms) and Macro Recorder/Player."""

    macros_updated = Signal()
    _state_signal = Signal(str)
    _count_signal = Signal(int)
    _autoclick_ui_sig = Signal(bool)
    _captured_key_sig = Signal(str)
    _captured_hotkey_sig = Signal(str)

    def __init__(
        self,
        store: ConfigStore,
        engine: MacroEngine,
        autoclicker: AutoClicker,
        keybind_engine: KeybindEngine,
    ) -> None:
        super().__init__()
        self.store = store
        self.engine = engine
        self.autoclicker = autoclicker
        self.keybind_engine = keybind_engine

        self._state_signal.connect(self._apply_engine_state)
        self._count_signal.connect(self._update_record_count)
        self._autoclick_ui_sig.connect(self._update_autoclick_btn)
        self._captured_key_sig.connect(self._apply_captured_input_key)
        self._captured_hotkey_sig.connect(self._apply_captured_hotkey)

        self._build_ui()
        self.refresh_list()

    def on_engine_state(self, status: str) -> None:
        self._state_signal.emit(status)

    def on_record_count(self, count: int) -> None:
        self._count_signal.emit(count)

    def on_autoclick_changed(self, active: bool) -> None:
        self._autoclick_ui_sig.emit(active)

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

        # --- Card 1: Auto-Clicker & Auto-Keyer (down to 1 ms, Roblox-only) ---
        ac_card = QFrame()
        ac_card.setObjectName("Card")
        ac_lay = QVBoxLayout(ac_card)
        ac_lay.setContentsMargins(10, 8, 10, 8)
        ac_lay.setSpacing(6)

        ac_hdr = QHBoxLayout()
        t1 = QLabel("Auto-Clicker & Keyer (Roblox-Only)")
        t1.setObjectName("SectionTitle")
        ac_hdr.addWidget(t1)
        ac_hdr.addStretch(1)
        self.ac_toggle_btn = QPushButton("OFF")
        self.ac_toggle_btn.setFixedWidth(74)
        self.ac_toggle_btn.clicked.connect(lambda: self.autoclicker.toggle())
        ac_hdr.addWidget(self.ac_toggle_btn)
        ac_lay.addLayout(ac_hdr)

        row_ms = QHBoxLayout()
        row_ms.addWidget(QLabel("Interval:"))
        self.interval_spin = QDoubleSpinBox()
        self.interval_spin.setRange(1.0, 10000.0)
        self.interval_spin.setDecimals(1)
        self.interval_spin.setSingleStep(1.0)
        self.interval_spin.setSuffix(" ms")
        self.interval_spin.setValue(max(1.0, float(s.autoclick_interval_ms)))
        self.interval_spin.setToolTip("1.0 ms = 1,000 inputs/sec")
        self.interval_spin.valueChanged.connect(self._on_ac_opts_changed)
        row_ms.addWidget(self.interval_spin)

        self.range_chk = QCheckBox("Range")
        self.range_chk.setChecked(s.autoclick_use_range)
        self.range_chk.setToolTip("Randomize interval between min and max ms for anti-bot humanization")
        self.range_chk.toggled.connect(self._on_ac_opts_changed)
        row_ms.addWidget(self.range_chk)

        self.interval_max_spin = QDoubleSpinBox()
        self.interval_max_spin.setRange(1.0, 10000.0)
        self.interval_max_spin.setDecimals(1)
        self.interval_max_spin.setSingleStep(1.0)
        self.interval_max_spin.setSuffix(" ms")
        self.interval_max_spin.setValue(max(1.0, float(s.autoclick_interval_max_ms)))
        self.interval_max_spin.setVisible(s.autoclick_use_range)
        self.interval_max_spin.valueChanged.connect(self._on_ac_opts_changed)
        row_ms.addWidget(self.interval_max_spin)

        self.rate_lbl = QLabel("")
        self.rate_lbl.setObjectName("MutedLabel")
        row_ms.addWidget(self.rate_lbl)

        row_ms.addStretch(1)
        row_ms.addWidget(QLabel("Hotkey:"))
        self.ac_hotkey_btn = QPushButton(format_key_label(s.autoclick_hotkey))
        self.ac_hotkey_btn.clicked.connect(self._capture_hotkey)
        row_ms.addWidget(self.ac_hotkey_btn)
        ac_lay.addLayout(row_ms)

        row_inp = QHBoxLayout()
        row_inp.addWidget(QLabel("Input:"))
        self.input_combo = QComboBox()
        self.input_combo.addItem("Mouse Left Click", "mouse_left")
        self.input_combo.addItem("Mouse Right Click", "mouse_right")
        self.input_combo.addItem("Mouse Middle Click", "mouse_middle")
        self.input_combo.addItem("Keyboard Key...", "keyboard")
        cur_inp = (s.autoclick_input_type or "mouse_left").lower()
        if cur_inp in ("mouse_left", "mouse_right", "mouse_middle"):
            self.input_combo.setCurrentIndex(self.input_combo.findData(cur_inp))
            self._custom_key = "space"
        else:
            self.input_combo.setCurrentIndex(self.input_combo.findData("keyboard"))
            self._custom_key = cur_inp
        self.input_combo.currentIndexChanged.connect(self._on_ac_opts_changed)
        row_inp.addWidget(self.input_combo, 1)

        self.pick_key_btn = QPushButton(f"Key: {format_key_label(self._custom_key)}")
        self.pick_key_btn.clicked.connect(self._capture_input_key)
        self.pick_key_btn.setVisible(self.input_combo.currentData() == "keyboard")
        row_inp.addWidget(self.pick_key_btn)
        ac_lay.addLayout(row_inp)

        root.addWidget(ac_card)

        # --- Card 2: Macro Recorder ---
        rec_card = QFrame()
        rec_card.setObjectName("Card")
        rec_lay = QVBoxLayout(rec_card)
        rec_lay.setContentsMargins(10, 8, 10, 8)
        rec_lay.setSpacing(6)

        row1 = QHBoxLayout()
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("New macro name (e.g. Auto Farm)")
        row1.addWidget(self.name_input, 1)

        self.rec_btn = QPushButton("Record")
        self.rec_btn.setObjectName("DangerBtn")
        self.rec_btn.clicked.connect(self._toggle_record)
        row1.addWidget(self.rec_btn)
        rec_lay.addLayout(row1)

        row2 = QHBoxLayout()
        self.mouse_move_chk = QCheckBox("Record mouse movement")
        self.mouse_move_chk.setToolTip("Off = records keystrokes + clicks only (cleaner for most games)")
        row2.addWidget(self.mouse_move_chk)
        row2.addStretch(1)
        self.rec_status_lbl = QLabel("Ready | Press F8 to Stop All")
        self.rec_status_lbl.setObjectName("MutedLabel")
        row2.addWidget(self.rec_status_lbl)
        rec_lay.addLayout(row2)

        root.addWidget(rec_card)

        # --- Saved Macros List ---
        title_lbl = QLabel("Saved Macros (Plays inside Roblox even in background)")
        title_lbl.setObjectName("SectionTitle")
        root.addWidget(title_lbl)

        self.macro_list = QListWidget()
        self.macro_list.setMinimumHeight(90)
        self.macro_list.currentItemChanged.connect(self._on_selection_changed)
        root.addWidget(self.macro_list, 1)

        # --- Playback Controls ---
        ctrl_card = QFrame()
        ctrl_card.setObjectName("Card")
        ctrl_lay = QVBoxLayout(ctrl_card)
        ctrl_lay.setContentsMargins(10, 8, 10, 8)
        ctrl_lay.setSpacing(6)

        opts_row = QHBoxLayout()
        opts_row.addWidget(QLabel("Speed:"))
        self.speed_spin = QDoubleSpinBox()
        self.speed_spin.setRange(0.25, 5.0)
        self.speed_spin.setSingleStep(0.25)
        self.speed_spin.setSuffix("x")
        self.speed_spin.setValue(1.0)
        self.speed_spin.valueChanged.connect(self._save_selected_options)
        opts_row.addWidget(self.speed_spin)

        opts_row.addSpacing(8)
        opts_row.addWidget(QLabel("Loops (0 = Forever):"))
        self.loop_spin = QSpinBox()
        self.loop_spin.setRange(0, 999)
        self.loop_spin.setValue(1)
        self.loop_spin.valueChanged.connect(self._save_selected_options)
        opts_row.addWidget(self.loop_spin)
        opts_row.addStretch(1)
        ctrl_lay.addLayout(opts_row)

        jitter_row = QHBoxLayout()
        jitter_row.addWidget(QLabel("Random Delay:"))
        self.jitter_min_spin = QDoubleSpinBox()
        self.jitter_min_spin.setRange(0.0, 5000.0)
        self.jitter_min_spin.setDecimals(0)
        self.jitter_min_spin.setSingleStep(5.0)
        self.jitter_min_spin.setSuffix(" ms")
        self.jitter_min_spin.setToolTip("Minimum random delay added to each macro step (anti-bot)")
        self.jitter_min_spin.valueChanged.connect(self._save_selected_options)
        jitter_row.addWidget(self.jitter_min_spin)

        jitter_row.addWidget(QLabel("to"))
        self.jitter_max_spin = QDoubleSpinBox()
        self.jitter_max_spin.setRange(0.0, 5000.0)
        self.jitter_max_spin.setDecimals(0)
        self.jitter_max_spin.setSingleStep(5.0)
        self.jitter_max_spin.setSuffix(" ms")
        self.jitter_max_spin.setToolTip("Maximum random delay added to each macro step (anti-bot)")
        self.jitter_max_spin.valueChanged.connect(self._save_selected_options)
        jitter_row.addWidget(self.jitter_max_spin)
        jitter_row.addStretch(1)
        ctrl_lay.addLayout(jitter_row)

        btn_row = QHBoxLayout()
        self.play_btn = QPushButton("Play Macro")
        self.play_btn.setObjectName("SuccessBtn")
        self.play_btn.clicked.connect(self._toggle_play)
        btn_row.addWidget(self.play_btn, 1)

        self.delete_btn = QPushButton("Delete")
        self.delete_btn.clicked.connect(self._delete_selected)
        btn_row.addWidget(self.delete_btn)
        ctrl_lay.addLayout(btn_row)

        root.addWidget(ctrl_card)

        scroll.setWidget(content)
        outer.addWidget(scroll)

        self._update_rate_label()
        self._update_autoclick_btn(self.autoclicker.active)

    def _update_rate_label(self) -> None:
        ms = max(1.0, float(self.interval_spin.value()))
        if self.range_chk.isChecked():
            hi = max(1.0, float(self.interval_max_spin.value()))
            lo, hi_v = min(ms, hi), max(ms, hi)
            self.rate_lbl.setText(f"({lo:.0f}-{hi_v:.0f} ms)")
        else:
            rate = 1000.0 / ms
            self.rate_lbl.setText(f"({rate:.0f}/s)" if rate >= 10 else f"({rate:.1f}/s)")

    def _on_ac_opts_changed(self) -> None:
        s = self.store.settings
        ms = max(1.0, float(self.interval_spin.value()))
        use_range = self.range_chk.isChecked()
        max_ms = max(1.0, float(self.interval_max_spin.value()))
        self.interval_max_spin.setVisible(use_range)

        s.autoclick_interval_ms = ms
        s.autoclick_interval_max_ms = max_ms
        s.autoclick_use_range = use_range
        s.autoclick_cps = round(1000.0 / ms, 1)
        sel = self.input_combo.currentData()
        is_kb = sel == "keyboard"
        self.pick_key_btn.setVisible(is_kb)
        s.autoclick_input_type = self._custom_key if is_kb else str(sel)
        if not is_kb and "_" in str(sel):
            s.autoclick_button = str(sel).split("_", 1)[1]

        self.autoclicker.interval_ms = ms
        self.autoclicker.interval_max_ms = max_ms
        self.autoclicker.use_range = use_range
        self.autoclicker.input_type = s.autoclick_input_type
        self.autoclicker.button = s.autoclick_button
        self._update_rate_label()
        self.store.save()

    def _capture_input_key(self) -> None:
        self.pick_key_btn.setText("Press any key...")
        self.keybind_engine.start_capture(lambda tok: self._captured_key_sig.emit(tok))

    def _apply_captured_input_key(self, token: str) -> None:
        if token.startswith("mouse_"):
            self.pick_key_btn.setText("Pick keyboard key...")
            return
        self._custom_key = token
        self.pick_key_btn.setText(f"Key: {format_key_label(token)}")
        self._on_ac_opts_changed()

    def _capture_hotkey(self) -> None:
        self.ac_hotkey_btn.setText("Press key...")
        self.keybind_engine.start_capture(lambda tok: self._captured_hotkey_sig.emit(tok))

    def _apply_captured_hotkey(self, token: str) -> None:
        self.store.settings.autoclick_hotkey = token
        self.store.save()
        self.ac_hotkey_btn.setText(format_key_label(token))

    def _update_autoclick_btn(self, active: bool) -> None:
        self.ac_toggle_btn.setText("ON" if active else "OFF")
        self.ac_toggle_btn.setObjectName("SuccessBtn" if active else "")
        self.ac_toggle_btn.style().unpolish(self.ac_toggle_btn)
        self.ac_toggle_btn.style().polish(self.ac_toggle_btn)

    def refresh_list(self, select_name: str | None = None) -> None:
        current = select_name or self._selected_macro_name()
        self.macro_list.blockSignals(True)
        self.macro_list.clear()
        for name, m in self.store.macros.items():
            total_dur = sum(float(e.get("delay", 0.0)) for e in m.events)
            loop_txt = "Forever" if m.loop_count == 0 else f"{m.loop_count}x"
            jit_txt = f"  |  +{int(m.jitter_min_ms)}-{int(m.jitter_max_ms)}ms" if m.jitter_max_ms > 0 else ""
            item = QListWidgetItem(
                f"{name}  |  {len(m.events)} steps ({total_dur:.1f}s)  |  {m.speed:.2g}x / {loop_txt}{jit_txt}"
            )
            item.setData(256, name)
            self.macro_list.addItem(item)
            if name == current:
                self.macro_list.setCurrentItem(item)
        if self.macro_list.currentRow() < 0 and self.macro_list.count() > 0:
            self.macro_list.setCurrentRow(0)
        self.macro_list.blockSignals(False)
        self._on_selection_changed()

    def _selected_macro_name(self) -> str | None:
        item = self.macro_list.currentItem()
        if not item:
            return None
        return item.data(256)

    def _on_selection_changed(self) -> None:
        name = self._selected_macro_name()
        m = self.store.macros.get(name) if name else None
        enabled = m is not None
        self.speed_spin.setEnabled(enabled)
        self.loop_spin.setEnabled(enabled)
        self.jitter_min_spin.setEnabled(enabled)
        self.jitter_max_spin.setEnabled(enabled)
        self.play_btn.setEnabled(enabled)
        self.delete_btn.setEnabled(enabled)
        if m:
            self.speed_spin.blockSignals(True)
            self.loop_spin.blockSignals(True)
            self.jitter_min_spin.blockSignals(True)
            self.jitter_max_spin.blockSignals(True)
            self.speed_spin.setValue(m.speed)
            self.loop_spin.setValue(m.loop_count)
            self.jitter_min_spin.setValue(m.jitter_min_ms)
            self.jitter_max_spin.setValue(m.jitter_max_ms)
            self.speed_spin.blockSignals(False)
            self.loop_spin.blockSignals(False)
            self.jitter_min_spin.blockSignals(False)
            self.jitter_max_spin.blockSignals(False)

    def _save_selected_options(self) -> None:
        name = self._selected_macro_name()
        if not name or name not in self.store.macros:
            return
        m = self.store.macros[name]
        m.speed = round(self.speed_spin.value(), 2)
        m.loop_count = int(self.loop_spin.value())
        m.jitter_min_ms = float(self.jitter_min_spin.value())
        m.jitter_max_ms = float(self.jitter_max_spin.value())
        self.store.save()
        self.refresh_list(select_name=name)

    def _toggle_record(self) -> None:
        if self.engine.is_recording:
            events = self.engine.stop_recording()
            if events:
                base_name = self.name_input.text().strip() or f"Macro {len(self.store.macros) + 1}"
                name = base_name
                suffix = 2
                while name in self.store.macros and not self.name_input.text().strip():
                    name = f"{base_name} ({suffix})"
                    suffix += 1
                self.store.macros[name] = MacroData(
                    name=name,
                    events=events,
                    loop_count=1,
                    speed=1.0,
                    record_mouse_moves=self.mouse_move_chk.isChecked(),
                )
                self.store.save()
                self.name_input.clear()
                self.refresh_list(select_name=name)
                self.macros_updated.emit()
                self.rec_status_lbl.setText(f"Saved '{name}' ({len(events)} steps)")
            else:
                self.rec_status_lbl.setText("No events recorded.")
        else:
            self.engine.start_recording(record_mouse_moves=self.mouse_move_chk.isChecked())

    def _toggle_play(self) -> None:
        if self.engine.is_playing:
            self.engine.stop_playback()
            return
        name = self._selected_macro_name()
        if name and name in self.store.macros:
            self.engine.play_macro(self.store.macros[name])

    def _delete_selected(self) -> None:
        name = self._selected_macro_name()
        if not name or name not in self.store.macros:
            return
        if self.engine.is_playing and self.engine.playing_name == name:
            self.engine.stop_playback()
        del self.store.macros[name]
        self.store.save()
        self.refresh_list()
        self.macros_updated.emit()

    def _update_record_count(self, count: int) -> None:
        if self.engine.is_recording:
            self.rec_status_lbl.setText(f"Recording: {count} steps (click Stop or press F8)")

    def _apply_engine_state(self, status: str) -> None:
        if status == "recording":
            self.rec_btn.setText("Stop Rec")
            self.play_btn.setEnabled(False)
            self.rec_status_lbl.setText("Recording... perform actions in Roblox")
        elif status.startswith("playing:"):
            name = status.split(":", 1)[1]
            self.rec_btn.setText("Record")
            self.play_btn.setText(f"Stop ({name})")
            self.play_btn.setObjectName("DangerBtn")
            self.play_btn.style().unpolish(self.play_btn)
            self.play_btn.style().polish(self.play_btn)
            self.rec_status_lbl.setText(f"Running '{name}' | Press F8 to stop")
        else:
            self.rec_btn.setText("Record")
            self.play_btn.setText("Play Macro")
            self.play_btn.setObjectName("SuccessBtn")
            self.play_btn.style().unpolish(self.play_btn)
            self.play_btn.style().polish(self.play_btn)
            self.play_btn.setEnabled(self._selected_macro_name() is not None)
            self.rec_status_lbl.setText(
                f"Ready | Press {self.store.settings.emergency_stop_key.upper()} to Stop All"
            )
