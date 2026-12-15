"""Sleek dark gaming-HUD stylesheet for ProtuBlox."""

from pathlib import Path

_CHECK_SVG_PATH = (Path(__file__).resolve().parent / "check.svg").as_posix()

DARK_STYLESHEET = """
QWidget {
    color: #E8ECF4;
    font-family: "Segoe UI", "Inter", sans-serif;
    font-size: 12px;
}

#RootFrame {
    background-color: rgba(20, 22, 28, 246);
    border-left: 1px solid rgba(148, 163, 184, 0.22);
    border-right: 1px solid rgba(148, 163, 184, 0.22);
    border-bottom: 1px solid rgba(148, 163, 184, 0.26);
    border-top: none;
    border-top-left-radius: 0px;
    border-top-right-radius: 0px;
    border-bottom-left-radius: 8px;
    border-bottom-right-radius: 8px;
}

#TopPillBar {
    background-color: rgba(22, 24, 31, 248);
    border-bottom: 1px solid rgba(255, 255, 255, 0.07);
    border-radius: 0px;
}

#TopPillBar[collapsed="true"] {
    border-bottom: none;
    border-top-left-radius: 0px;
    border-top-right-radius: 0px;
    border-bottom-left-radius: 7px;
    border-bottom-right-radius: 7px;
}

#MiniPeekBar {
    background-color: rgba(20, 22, 28, 236);
    border-top-left-radius: 0px;
    border-top-right-radius: 0px;
    border-bottom-left-radius: 7px;
    border-bottom-right-radius: 7px;
}

#MiniOpenBtn {
    background-color: #2563EB;
    border: 1px solid #3B82F6;
    border-radius: 4px;
    padding: 0px 7px;
    color: #FFFFFF;
    font-size: 10px;
    font-weight: 700;
}

#MiniOpenBtn:hover {
    background-color: #3B82F6;
}

#BrandLabel {
    font-weight: 700;
    font-size: 11px;
    color: #38BDF8;
    letter-spacing: 0.2px;
}

#GameBadge {
    background-color: rgba(56, 189, 248, 0.11);
    border: 1px solid rgba(56, 189, 248, 0.22);
    border-radius: 5px;
    padding: 1px 6px;
    color: #E0F2FE;
    font-weight: 600;
    font-size: 10px;
}

#CodesPillBtn {
    background-color: rgba(34, 197, 94, 0.14);
    border: 1px solid rgba(34, 197, 94, 0.34);
    border-radius: 5px;
    padding: 1px 7px;
    color: #86EFAC;
    font-weight: 600;
    font-size: 10px;
}

#CodesPillBtn:hover {
    background-color: rgba(34, 197, 94, 0.28);
}

QPushButton {
    background-color: #1E2738;
    border: 1px solid rgba(255, 255, 255, 0.10);
    border-radius: 7px;
    padding: 5px 10px;
    color: #E8ECF4;
    font-weight: 500;
}

QPushButton:hover {
    background-color: #28344B;
    border-color: rgba(56, 189, 248, 0.45);
}

QPushButton:pressed {
    background-color: #161E2C;
}

QPushButton:disabled {
    color: #64748B;
    background-color: #161C28;
}

QPushButton#PrimaryBtn {
    background-color: #2563EB;
    border: 1px solid #3B82F6;
    color: #FFFFFF;
    font-weight: 600;
}

QPushButton#PrimaryBtn:hover {
    background-color: #3B82F6;
}

QPushButton#DangerBtn {
    background-color: #B91C1C;
    border: 1px solid #EF4444;
    color: #FFFFFF;
    font-weight: 600;
}

QPushButton#DangerBtn:hover {
    background-color: #DC2626;
}

QPushButton#SuccessBtn {
    background-color: #15803D;
    border: 1px solid #22C55E;
    color: #FFFFFF;
    font-weight: 600;
}

QPushButton#SuccessBtn:hover {
    background-color: #16A34A;
}

QPushButton#IconBtn {
    background-color: rgba(255, 255, 255, 0.05);
    border: 1px solid rgba(255, 255, 255, 0.09);
    border-radius: 5px;
    padding: 1px 7px;
    font-size: 10px;
    font-weight: 600;
    color: #CBD5E1;
}

QPushButton#IconBtn:hover {
    background-color: rgba(56, 189, 248, 0.22);
    border-color: rgba(56, 189, 248, 0.50);
    color: #FFFFFF;
}

QPushButton#IconBtn[active="true"] {
    background-color: rgba(34, 197, 94, 0.26);
    border: 1px solid #22C55E;
    color: #DCFCE7;
}

QPushButton#IconBtn[warn="true"] {
    background-color: rgba(239, 68, 68, 0.28);
    border: 1px solid #EF4444;
    color: #FEE2E2;
}

QPushButton#CloseBtn {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 5px;
    padding: 1px 6px;
    color: #94A3B8;
    font-size: 10px;
    font-weight: 600;
}

QPushButton#TopMenuBtn {
    background-color: #2563EB;
    border: 1px solid #3B82F6;
    border-radius: 5px;
    padding: 1px 8px;
    color: #FFFFFF;
    font-size: 10px;
    font-weight: 600;
}

QPushButton#TopMenuBtn:hover {
    background-color: #3B82F6;
}

QPushButton#CloseBtn:hover {
    background-color: rgba(239, 68, 68, 0.25);
    border-color: rgba(239, 68, 68, 0.4);
    color: #FCA5A5;
}

QTabWidget::pane {
    border: none;
    background: transparent;
}

QTabBar::tab {
    background-color: rgba(255, 255, 255, 0.05);
    color: #94A3B8;
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 5px 14px;
    margin: 4px 3px 2px 3px;
    font-weight: 600;
    font-size: 11px;
}

QTabBar::tab:selected {
    background-color: rgba(37, 99, 235, 0.28);
    color: #F8FAFC;
    border: 1px solid rgba(56, 189, 248, 0.45);
}

QTabBar::tab:hover:!selected {
    background-color: rgba(255, 255, 255, 0.08);
    color: #E2E8F0;
}

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background-color: #131926;
    border: 1px solid rgba(255, 255, 255, 0.12);
    border-radius: 7px;
    padding: 4px 8px;
    color: #F1F5F9;
}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {
    border-color: #38BDF8;
}

QComboBox::drop-down {
    border: none;
    width: 18px;
}

QComboBox QAbstractItemView {
    background-color: #131926;
    border: 1px solid rgba(56, 189, 248, 0.4);
    selection-background-color: #2563EB;
}

QListWidget {
    background-color: #111722;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 8px;
    padding: 4px;
    outline: none;
}

QListWidget::item {
    padding: 6px 8px;
    border-radius: 6px;
}

QListWidget::item:selected {
    background-color: rgba(37, 99, 235, 0.35);
    color: #FFFFFF;
}

QScrollArea {
    border: none;
    background: transparent;
}

QScrollBar:vertical {
    background: transparent;
    width: 7px;
    margin: 2px;
}

QScrollBar::handle:vertical {
    background: rgba(148, 163, 184, 0.35);
    border-radius: 3px;
    min-height: 24px;
}

QScrollBar::handle:vertical:hover {
    background: rgba(56, 189, 248, 0.65);
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

QFrame#Card {
    background-color: rgba(24, 32, 48, 0.85);
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 9px;
}

QFrame#CodeCard {
    background-color: rgba(22, 30, 46, 0.90);
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 8px;
}

QFrame#CodeCard[used="true"] {
    background-color: rgba(18, 22, 32, 0.55);
    border: 1px solid rgba(255, 255, 255, 0.04);
}

QLabel#CodeText {
    font-family: "Cascadia Code", "Consolas", monospace;
    font-size: 13px;
    font-weight: 700;
    color: #38BDF8;
}

QLabel#CodeText[used="true"] {
    color: #64748B;
    text-decoration: line-through;
}

QPushButton#UsedToggleBtn {
    background-color: rgba(255, 255, 255, 0.05);
    border: 1px solid rgba(148, 163, 184, 0.35);
    border-radius: 6px;
    padding: 2px 8px;
    color: #94A3B8;
    font-size: 11px;
    font-weight: 600;
}

QPushButton#UsedToggleBtn:hover {
    border-color: rgba(34, 197, 94, 0.65);
    color: #E2E8F0;
}

QPushButton#UsedToggleBtn[used="true"] {
    background-color: rgba(34, 197, 94, 0.24);
    border: 1px solid #22C55E;
    color: #86EFAC;
}

QLabel#MutedLabel {
    color: #94A3B8;
    font-size: 11px;
}

QLabel#NewBadge {
    background-color: rgba(34, 197, 94, 0.22);
    border: 1px solid rgba(34, 197, 94, 0.5);
    border-radius: 5px;
    padding: 1px 5px;
    color: #86EFAC;
    font-size: 10px;
    font-weight: 700;
}

QLabel#SectionTitle {
    font-size: 12px;
    font-weight: 700;
    color: #CBD5E1;
}

QCheckBox {
    spacing: 6px;
}

QCheckBox::indicator {
    width: 15px;
    height: 15px;
    border-radius: 4px;
    border: 1px solid rgba(148, 163, 184, 0.45);
    background-color: #131926;
}

QCheckBox::indicator:checked {
    background-color: #2563EB;
    border-color: #38BDF8;
    image: url(__CHECK_SVG__);
}

QSlider::groove:horizontal {
    height: 5px;
    background: #1E293B;
    border-radius: 3px;
}

QSlider::handle:horizontal {
    background: #38BDF8;
    width: 14px;
    height: 14px;
    margin: -5px 0;
    border-radius: 7px;
}

QProgressBar {
    background-color: #131926;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 4px;
}

QProgressBar::chunk {
    background-color: #38BDF8;
    border-radius: 3px;
}
""".replace("__CHECK_SVG__", _CHECK_SVG_PATH)
