"""Shared colours and metrics so FEX's little windows match each other."""

BACKGROUND = "#1d1b1a"
BACKGROUND_ALT = "#272423"
BORDER = "#f08a24"
TEXT = "#f6e9dc"
TEXT_DIM = "#b3a69b"
ACCENT = "#ffa93c"

RADIUS = 10
PADDING = 12
TAIL_HEIGHT = 10
MAX_BUBBLE_WIDTH = 260

INPUT_STYLE = f"""
QLineEdit {{
    background: {BACKGROUND};
    color: {TEXT};
    border: 2px solid {BORDER};
    border-radius: {RADIUS}px;
    padding: 7px 10px;
    font-size: 13px;
    selection-background-color: {ACCENT};
    selection-color: {BACKGROUND};
}}
"""

LIST_WINDOW_STYLE = f"""
QWidget#resultsRoot {{
    background: {BACKGROUND};
    border: 2px solid {BORDER};
    border-radius: {RADIUS}px;
}}
QLabel#resultsTitle {{
    color: {ACCENT};
    font-size: 13px;
    font-weight: bold;
    padding: 2px;
}}
QLabel#resultsHint {{
    color: {TEXT_DIM};
    font-size: 11px;
    padding: 2px;
}}
QListWidget {{
    background: {BACKGROUND_ALT};
    color: {TEXT};
    border: 1px solid #3a3533;
    border-radius: 6px;
    font-size: 12px;
    outline: none;
}}
QListWidget::item {{ padding: 5px 6px; }}
QListWidget::item:selected {{ background: {BORDER}; color: {BACKGROUND}; }}
QPushButton {{
    background: {BACKGROUND_ALT};
    color: {TEXT};
    border: 1px solid {BORDER};
    border-radius: 6px;
    padding: 6px 12px;
    font-size: 12px;
}}
QPushButton:hover {{ background: {BORDER}; color: {BACKGROUND}; }}
"""
