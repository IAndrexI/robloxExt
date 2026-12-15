"""Roblox-matched dark Foundation stylesheet for ProtuBlox (#191A1E title bar)."""

from pathlib import Path

_CHECK_SVG_PATH = (Path(__file__).resolve().parent / "check.svg").as_posix()

DARK_STYLESHEET = """
QWidget {
    color: #F2F3F5;
    font-family: "Segoe UI", "Inter", sans-serif;
    font-size: 12px;
}

#RootFrame {
    background-color: #1F2126;
    border-left: 1px solid rgba(255, 255, 255, 0.09);
    border-right: 1px solid rgba(255, 255, 255, 0.09);
    border-bottom: 1px solid rgba(255, 255, 255, 0.11);
    border-top: none;
    border-top-left-radius: 0px;
    border-top-right-radius: 0px;
    border-bottom-left-radius: 8px;
    border-bottom-right-radius: 8px;
}

#RootFrame[collapsed="true"] {
    background-color: #191A1E;
    border-left: 1px solid rgba(255, 255, 255, 0.06);
    border-right: 1px solid rgba(255, 255, 255, 0.06);
    border-bottom: 1px solid rgba(255, 255, 255, 0.08);
    border-top: none;
    border-bottom-left-radius: 6px;
    border-bottom-right-radius: 6px;
}

#TopPillBar {
    background-color: #191A1E;
    border-bottom: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 0px;
}

#TopPillBar[collapsed="true"] {
    background-color: #191A1E;
    border-bottom: none;
    border-top-left-radius: 0px;
    border-top-right-radius: 0px;
    border-bottom-left-radius: 6px;
    border-bottom-right-radius: 6px;
}

#MiniPeekBar {
    background-color: #191A1E;
    border-top-left-radius: 0px;
    border-top-right-radius: 0px;
    border-bottom-left-radius: 6px;
    border-bottom-right-radius: 6px;
}

#MiniOpenBtn {
    background-color: #335FFF;
    border: none;
    border-radius: 4px;
    padding: 0px 8px;
    color: #FFFFFF;
    font-size: 10px;
    font-weight: 700;
}

#MiniOpenBtn:hover {
    background-color: #4A72FF;
}

#BrandLabel {
    font-weight: 700;
    font-size: 11px;
    color: #F7F7F8;
    letter-spacing: 0.2px;
}

#GameBadge {
    background-color: #272930;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 4px;
    padding: 1px 6px;
    color: #D5D7DD;
    font-weight: 600;
    font-size: 10px;
}

#CodesPillBtn {
    background-color: rgba(0, 176, 111, 0.16);
    border: 1px solid rgba(0, 176, 111, 0.42);
    border-radius: 4px;
    padding: 1px 7px;
    color: #5CE0A8;
    font-weight: 600;
    font-size: 10px;
}

#CodesPillBtn:hover {
    background-color: rgba(0, 176, 111, 0.28);
}

QPushButton {
    background-color: #2C2E36;
    border: 1px solid rgba(255, 255, 255, 0.10);
    border-radius: 6px;
    padding: 5px 10px;
    color: #F2F3F5;
    font-weight: 500;
}

QPushButton:hover {
    background-color: #383B45;
    border-color: rgba(255, 255, 255, 0.20);
}

QPushButton:pressed {
    background-color: #23252C;
}

QPushButton:disabled {
    color: #6B6E78;
    background-color: #22242A;
}

QPushButton#PrimaryBtn {
    background-color: #335FFF;
    border: 1px solid #4A72FF;
    color: #FFFFFF;
    font-weight: 600;
}

QPushButton#PrimaryBtn:hover {
    background-color: #4A72FF;
}

QPushButton#DangerBtn {
    background-color: #D9303E;
    border: 1px solid #F04754;
    color: #FFFFFF;
    font-weight: 600;
}

QPushButton#DangerBtn:hover {
    background-color: #E8404E;
}

QPushButton#SuccessBtn {
    background-color: #009E63;
    border: 1px solid #00B873;
    color: #FFFFFF;
    font-weight: 600;
}

QPushButton#SuccessBtn:hover {
    background-color: #00B873;
}

QPushButton#IconBtn {
    background-color: #272930;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 4px;
    padding: 1px 7px;
    font-size: 10px;
    font-weight: 600;
    color: #D5D7DD;
}

QPushButton#IconBtn:hover {
    background-color: #353842;
    border-color: rgba(255, 255, 255, 0.22);
    color: #FFFFFF;
}

QPushButton#IconBtn[active="true"] {
    background-color: rgba(0, 176, 111, 0.26);
    border: 1px solid #00B06F;
    color: #D2FCEB;
}

QPushButton#IconBtn[warn="true"] {
    background-color: rgba(217, 48, 62, 0.30);
    border: 1px solid #F04754;
    color: #FFE4E6;
}

QPushButton#TopMenuBtn {
    background-color: #335FFF;
    border: 1px solid #4A72FF;
    border-radius: 4px;
    padding: 1px 8px;
    color: #FFFFFF;
    font-size: 10px;
    font-weight: 600;
}

QPushButton#TopMenuBtn:hover {
    background-color: #4A72FF;
}

QPushButton#CloseBtn {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 4px;
    padding: 1px 6px;
    color: #A6A8B1;
    font-size: 10px;
    font-weight: 600;
}

QPushButton#CloseBtn:hover {
    background-color: rgba(255, 255, 255, 0.09);
    color: #FFFFFF;
}

QTabWidget::pane {
    border: none;
    background: transparent;
}

QTabBar::tab {
    background-color: #272930;
    color: #B4B6BE;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 5px 14px;
    margin: 4px 3px 2px 3px;
    font-weight: 600;
    font-size: 11px;
}

QTabBar::tab:selected {
    background-color: #335FFF;
    color: #FFFFFF;
    border: 1px solid #4A72FF;
}

QTabBar::tab:hover:!selected {
    background-color: #32353E;
    color: #F2F3F5;
}

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background-color: #16171B;
    border: 1px solid rgba(255, 255, 255, 0.11);
    border-radius: 6px;
    padding: 4px 8px;
    color: #F2F3F5;
}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {
    border-color: #335FFF;
}

QComboBox::drop-down {
    border: none;
    width: 18px;
}

QComboBox QAbstractItemView {
    background-color: #1B1D22;
    border: 1px solid rgba(255, 255, 255, 0.14);
    selection-background-color: #335FFF;
}

QListWidget {
    background-color: #18191D;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 7px;
    padding: 4px;
    outline: none;
}

QListWidget::item {
    padding: 6px 8px;
    border-radius: 5px;
}

QListWidget::item:selected {
    background-color: #335FFF;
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
    background: rgba(180, 182, 190, 0.32);
    border-radius: 3px;
    min-height: 24px;
}

QScrollBar::handle:vertical:hover {
    background: rgba(242, 243, 245, 0.55);
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

QFrame#Card {
    background-color: #272930;
    border: 1px solid rgba(255, 255, 255, 0.07);
    border-radius: 8px;
}

QFrame#CodeCard {
    background-color: #272930;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 7px;
}

QFrame#CodeCard[used="true"] {
    background-color: #1C1E23;
    border: 1px solid rgba(255, 255, 255, 0.04);
}

QLabel#CodeText {
    font-family: "Cascadia Code", "Consolas", monospace;
    font-size: 13px;
    font-weight: 700;
    color: #7AA2FF;
}

QLabel#CodeText[used="true"] {
    color: #6B6E78;
    text-decoration: line-through;
}

QPushButton#UsedToggleBtn {
    background-color: #1F2126;
    border: 1px solid rgba(255, 255, 255, 0.16);
    border-radius: 5px;
    padding: 2px 8px;
    color: #B4B6BE;
    font-size: 11px;
    font-weight: 600;
}

QPushButton#UsedToggleBtn:hover {
    border-color: #00B06F;
    color: #FFFFFF;
}

QPushButton#UsedToggleBtn[used="true"] {
    background-color: rgba(0, 176, 111, 0.24);
    border: 1px solid #00B06F;
    color: #5CE0A8;
}

QLabel#MutedLabel {
    color: #A6A8B1;
    font-size: 11px;
}

QLabel#NewBadge {
    background-color: rgba(0, 176, 111, 0.22);
    border: 1px solid rgba(0, 176, 111, 0.5);
    border-radius: 4px;
    padding: 1px 5px;
    color: #5CE0A8;
    font-size: 10px;
    font-weight: 700;
}

QLabel#SectionTitle {
    font-size: 12px;
    font-weight: 700;
    color: #E3E5EA;
}

QCheckBox {
    spacing: 6px;
}

QCheckBox::indicator {
    width: 15px;
    height: 15px;
    border-radius: 4px;
    border: 1px solid rgba(255, 255, 255, 0.25);
    background-color: #16171B;
}

QCheckBox::indicator:checked {
    background-color: #335FFF;
    border-color: #4A72FF;
    image: url(__CHECK_SVG__);
}

QSlider::groove:horizontal {
    height: 5px;
    background: #16171B;
    border-radius: 3px;
}

QSlider::handle:horizontal {
    background: #335FFF;
    width: 14px;
    height: 14px;
    margin: -5px 0;
    border-radius: 7px;
}

QProgressBar {
    background-color: #16171B;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 4px;
}

QProgressBar::chunk {
    background-color: #335FFF;
    border-radius: 3px;
}
""".replace("__CHECK_SVG__", _CHECK_SVG_PATH)
