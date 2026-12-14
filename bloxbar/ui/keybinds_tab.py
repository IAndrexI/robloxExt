"""Keybinds tab: custom key remapping and hotkey-to-action bindings."""

from __future__ import annotations

import uuid

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..config import ConfigStore, KeybindData
from ..keybind_engine import KeybindEngine

ACTION_LABELS = [
    ("remap_key", "Remap to Key"),
    ("run_macro", "Run / Toggle Macro"),
    ("toggle_autoclicker", "Toggle Auto-Clicker"),
    ("toggle_antiafk", "Toggle Anti-AFK"),
    ("toggle_overlay", "Toggle Overlay Menu"),
]
ACTION_MAP = dict(ACTION_LABELS)


def format_key_label(token: str) -> str:
    if not token:
        return "Unset"
    return token.replace("mouse_", "Mouse ").replace("_", " ").upper()


class KeybindsTab(QWidget):
    """Add, toggle, and delete custom keybindings and key remaps."""

    binds_count_changed = Signal(int)
    _captured_trigger = Signal(str)
    _captured_target = Signal(str)

    def __init__(self, store: ConfigStore, keybind_engine: KeybindEngine) -> None:
        super().__init__()
        self.store = store
        self.keybind_engine = keybind_engine
        self._trigger_key: str = ""
        self._target_key: str = ""

        self._captured_trigger.connect(self._on_trigger_captured)
        self._captured_target.connect(self._on_target_captured)

        self._build_ui()
        self.refresh_macros_dropdown()
        self.refresh_binds_list()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 6, 10, 10)
        root.setSpacing(8)

        # Creator card
        form_card = QFrame()
        form_card.setObjectName("Card")
        form_lay = QVBoxLayout(form_card)
        form_lay.setContentsMargins(10, 8, 10, 8)
        form_lay.setSpacing(6)

        row1 = QHBoxLayout()
        row1.addWidget(QLabel("Trigger:"))
        self.trigger_btn = QPushButton("Click to bind key...")
        self.trigger_btn.setToolTip("Supports keyboard keys and Mouse Middle / Side (X1, X2) buttons")
        self.trigger_btn.clicked.connect(self._capture_trigger)
        row1.addWidget(self.trigger_btn, 1)

        row1.addWidget(QLabel("Action:"))
        self.action_combo = QComboBox()
        for code, label in ACTION_LABELS:
            self.action_combo.addItem(label, code)
        self.action_combo.currentIndexChanged.connect(self._update_target_ui)
        row1.addWidget(self.action_combo, 1)
        form_lay.addLayout(row1)

        row2 = QHBoxLayout()
        self.target_lbl = QLabel("Target Key:")
        row2.addWidget(self.target_lbl)

        self.target_key_btn = QPushButton("Click to pick key...")
        self.target_key_btn.clicked.connect(self._capture_target)
        row2.addWidget(self.target_key_btn, 1)

        self.target_macro_combo = QComboBox()
        self.target_macro_combo.hide()
        row2.addWidget(self.target_macro_combo, 1)

        self.roblox_only_chk = QCheckBox("Roblox only")
        self.roblox_only_chk.setChecked(True)
        row2.addWidget(self.roblox_only_chk)

        self.add_btn = QPushButton("Add Bind")
        self.add_btn.setObjectName("PrimaryBtn")
        self.add_btn.clicked.connect(self._add_bind)
        row2.addWidget(self.add_btn)
        form_lay.addLayout(row2)

        root.addWidget(form_card)

        title = QLabel("Active Keybinds & Remaps")
        title.setObjectName("SectionTitle")
        root.addWidget(title)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list_container = QWidget()
        self.list_layout = QVBoxLayout(self.list_container)
        self.list_layout.setContentsMargins(0, 0, 4, 0)
        self.list_layout.setSpacing(6)
        self.list_layout.addStretch(1)
        self.scroll.setWidget(self.list_container)
        root.addWidget(self.scroll, 1)

        self._update_target_ui()

    def refresh_macros_dropdown(self) -> None:
        self.target_macro_combo.clear()
        for name in self.store.macros.keys():
            self.target_macro_combo.addItem(name)

    def _update_target_ui(self) -> None:
        action = self.action_combo.currentData()
        if action == "remap_key":
            self.target_lbl.setText("Target Key:")
            self.target_lbl.show()
            self.target_key_btn.show()
            self.target_macro_combo.hide()
        elif action == "run_macro":
            self.target_lbl.setText("Macro:")
            self.target_lbl.show()
            self.target_key_btn.hide()
            self.target_macro_combo.show()
            self.refresh_macros_dropdown()
        else:
            self.target_lbl.hide()
            self.target_key_btn.hide()
            self.target_macro_combo.hide()

    def _capture_trigger(self) -> None:
        self.trigger_btn.setText("Press any key / side button...")
        self.keybind_engine.start_capture(lambda tok: self._captured_trigger.emit(tok))

    def _on_trigger_captured(self, token: str) -> None:
        self._trigger_key = token
        self.trigger_btn.setText(format_key_label(token))

    def _capture_target(self) -> None:
        self.target_key_btn.setText("Press target key...")
        self.keybind_engine.start_capture(lambda tok: self._captured_target.emit(tok))

    def _on_target_captured(self, token: str) -> None:
        if token.startswith("mouse_"):
            self.target_key_btn.setText("Pick keyboard key...")
            return
        self._target_key = token
        self.target_key_btn.setText(format_key_label(token))

    def _add_bind(self) -> None:
        if not self._trigger_key:
            self.trigger_btn.setText("Pick trigger first!")
            return
        action = self.action_combo.currentData()
        target = ""
        if action == "remap_key":
            if not self._target_key:
                self.target_key_btn.setText("Pick target first!")
                return
            target = self._target_key
        elif action == "run_macro":
            target = self.target_macro_combo.currentText().strip()
            if not target:
                return

        kb = KeybindData(
            id=uuid.uuid4().hex[:8],
            trigger=self._trigger_key,
            action_type=action,
            target=target,
            enabled=True,
            roblox_only=self.roblox_only_chk.isChecked(),
        )
        self.store.keybinds.append(kb)
        self.store.save()

        self._trigger_key = ""
        self._target_key = ""
        self.trigger_btn.setText("Click to bind key...")
        self.target_key_btn.setText("Click to pick key...")
        self.refresh_binds_list()

    def refresh_binds_list(self) -> None:
        while self.list_layout.count() > 1:
            item = self.list_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        if not self.store.keybinds:
            empty = QLabel("No custom keybinds yet. Create one above to remap keys or trigger macros.")
            empty.setObjectName("MutedLabel")
            empty.setWordWrap(True)
            self.list_layout.insertWidget(0, empty)
            self.binds_count_changed.emit(0)
            return

        for kb in self.store.keybinds:
            card = QFrame()
            card.setObjectName("CodeCard")
            row = QHBoxLayout(card)
            row.setContentsMargins(10, 6, 10, 6)
            row.setSpacing(8)

            chk = QCheckBox()
            chk.setChecked(kb.enabled)
            chk.toggled.connect(lambda state, bind_id=kb.id: self._toggle_bind(bind_id, state))
            row.addWidget(chk)

            trig_lbl = QLabel(format_key_label(kb.trigger))
            trig_lbl.setObjectName("CodeText")
            row.addWidget(trig_lbl)

            arrow = QLabel("->")
            arrow.setObjectName("MutedLabel")
            row.addWidget(arrow)

            if kb.action_type == "remap_key":
                desc = f"Key {format_key_label(kb.target)}"
            elif kb.action_type == "run_macro":
                desc = f"Macro: {kb.target}"
            else:
                desc = ACTION_MAP.get(kb.action_type, kb.action_type)

            desc_lbl = QLabel(desc)
            row.addWidget(desc_lbl, 1)

            if kb.roblox_only:
                scope_lbl = QLabel("Roblox")
                scope_lbl.setObjectName("NewBadge")
                row.addWidget(scope_lbl)

            del_btn = QPushButton("Remove")
            del_btn.setObjectName("CloseBtn")
            del_btn.clicked.connect(lambda _c=False, bind_id=kb.id: self._delete_bind(bind_id))
            row.addWidget(del_btn)

            self.list_layout.insertWidget(self.list_layout.count() - 1, card)
        self.binds_count_changed.emit(len(self.store.keybinds))

    def _toggle_bind(self, bind_id: str, enabled: bool) -> None:
        for kb in self.store.keybinds:
            if kb.id == bind_id:
                kb.enabled = enabled
                break
        self.store.save()

    def _delete_bind(self, bind_id: str) -> None:
        self.store.keybinds = [kb for kb in self.store.keybinds if kb.id != bind_id]
        self.store.save()
        self.refresh_binds_list()
