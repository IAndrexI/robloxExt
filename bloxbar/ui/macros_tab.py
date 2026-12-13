"""Macros tab: record, save, loop, speed-adjust, and play keyboard/mouse macros."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..config import ConfigStore, MacroData
from ..macro_engine import MacroEngine


class MacrosTab(QWidget):
    """Macro recorder, manager, and playback controls."""

    macros_updated = Signal()
    _state_signal = Signal(str)
    _count_signal = Signal(int)

    def __init__(self, store: ConfigStore, engine: MacroEngine) -> None:
        super().__init__()
        self.store = store
        self.engine = engine

        self._state_signal.connect(self._apply_engine_state)
        self._count_signal.connect(self._update_record_count)

        self._build_ui()
        self.refresh_list()

    def on_engine_state(self, status: str) -> None:
        self._state_signal.emit(status)

    def on_record_count(self, count: int) -> None:
        self._count_signal.emit(count)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 6, 10, 10)
        root.setSpacing(8)

        # Recorder card
        rec_card = QFrame()
        rec_card.setObjectName("Card")
        rec_lay = QVBoxLayout(rec_card)
        rec_lay.setContentsMargins(10, 8, 10, 8)
        rec_lay.setSpacing(6)

        row1 = QHBoxLayout()
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("New macro name (e.g. Auto Farm)")
        row1.addWidget(self.name_input, 1)

        self.rec_btn = QPushButton("● Record")
        self.rec_btn.setObjectName("DangerBtn")
        self.rec_btn.clicked.connect(self._toggle_record)
        row1.addWidget(self.rec_btn)
        rec_lay.addLayout(row1)

        row2 = QHBoxLayout()
        self.mouse_move_chk = QCheckBox("Record mouse movement")
        self.mouse_move_chk.setToolTip("Off = records keystrokes + clicks only (cleaner for most games)")
        row2.addWidget(self.mouse_move_chk)
        row2.addStretch(1)
        self.rec_status_lbl = QLabel("Ready • Press F8 to Emergency Stop")
        self.rec_status_lbl.setObjectName("MutedLabel")
        row2.addWidget(self.rec_status_lbl)
        rec_lay.addLayout(row2)

        root.addWidget(rec_card)

        # Saved macros list
        title_lbl = QLabel("Saved Macros")
        title_lbl.setObjectName("SectionTitle")
        root.addWidget(title_lbl)

        self.macro_list = QListWidget()
        self.macro_list.currentItemChanged.connect(self._on_selection_changed)
        root.addWidget(self.macro_list, 1)

        # Playback controls card for selected macro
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
        opts_row.addWidget(QLabel("Loops (0 = ∞):"))
        self.loop_spin = QSpinBox()
        self.loop_spin.setRange(0, 999)
        self.loop_spin.setValue(1)
        self.loop_spin.valueChanged.connect(self._save_selected_options)
        opts_row.addWidget(self.loop_spin)
        opts_row.addStretch(1)
        ctrl_lay.addLayout(opts_row)

        btn_row = QHBoxLayout()
        self.play_btn = QPushButton("▶ Play Selected")
        self.play_btn.setObjectName("SuccessBtn")
        self.play_btn.clicked.connect(self._toggle_play)
        btn_row.addWidget(self.play_btn, 1)

        self.delete_btn = QPushButton("Delete")
        self.delete_btn.clicked.connect(self._delete_selected)
        btn_row.addWidget(self.delete_btn)
        ctrl_lay.addLayout(btn_row)

        root.addWidget(ctrl_card)

    def refresh_list(self, select_name: str | None = None) -> None:
        current = select_name or self._selected_macro_name()
        self.macro_list.blockSignals(True)
        self.macro_list.clear()
        for name, m in self.store.macros.items():
            total_dur = sum(float(e.get("delay", 0.0)) for e in m.events)
            loop_txt = "∞" if m.loop_count == 0 else f"{m.loop_count}x"
            item = QListWidgetItem(
                f"{name}   •   {len(m.events)} steps ({total_dur:.1f}s)   •   {m.speed:.2g}x / {loop_txt}"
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
        self.play_btn.setEnabled(enabled)
        self.delete_btn.setEnabled(enabled)
        if m:
            self.speed_spin.blockSignals(True)
            self.loop_spin.blockSignals(True)
            self.speed_spin.setValue(m.speed)
            self.loop_spin.setValue(m.loop_count)
            self.speed_spin.blockSignals(False)
            self.loop_spin.blockSignals(False)

    def _save_selected_options(self) -> None:
        name = self._selected_macro_name()
        if not name or name not in self.store.macros:
            return
        m = self.store.macros[name]
        m.speed = round(self.speed_spin.value(), 2)
        m.loop_count = int(self.loop_spin.value())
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
            self.rec_status_lbl.setText(f"● Recording... {count} steps (click Stop or press F8)")

    def _apply_engine_state(self, status: str) -> None:
        if status == "recording":
            self.rec_btn.setText("■ Stop Rec")
            self.play_btn.setEnabled(False)
            self.rec_status_lbl.setText("● Recording... perform actions in Roblox")
        elif status.startswith("playing:"):
            name = status.split(":", 1)[1]
            self.rec_btn.setText("● Record")
            self.play_btn.setText(f"■ Stop ({name})")
            self.play_btn.setObjectName("DangerBtn")
            self.play_btn.style().unpolish(self.play_btn)
            self.play_btn.style().polish(self.play_btn)
            self.rec_status_lbl.setText(f"▶ Running '{name}' • Press F8 to stop")
        else:
            self.rec_btn.setText("● Record")
            self.play_btn.setText("▶ Play Selected")
            self.play_btn.setObjectName("SuccessBtn")
            self.play_btn.style().unpolish(self.play_btn)
            self.play_btn.style().polish(self.play_btn)
            self.play_btn.setEnabled(self._selected_macro_name() is not None)
            self.rec_status_lbl.setText(
                f"Ready • Press {self.store.settings.emergency_stop_key.upper()} to Emergency Stop"
            )
