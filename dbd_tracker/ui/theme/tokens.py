"""DBD Tracker's own restrained dark theme, shared by every Qt view."""
BACKGROUND = "#17191b"
PANEL = "#202225"
BORDER = "#303236"
ACCENT = "#cf5056"
SURVIVOR = "#779ad2"
KILLER = "#c77996"
TEXT = "#eef0f2"
MUTED = "#a1a5ac"
SUCCESS = "#66c28a"
WARNING = "#efa464"
ERROR = "#f08389"

def stylesheet():
    return f"""
    QWidget {{ background: {BACKGROUND}; color: {TEXT}; font-family: 'Segoe UI'; font-size: 13px; }}
    QFrame[panel="true"] {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 6px; }}
    QLabel[panelText="true"] {{ background: transparent; }}
    QLabel[heading="true"] {{ font-size: 25px; font-weight: 600; }}
    QLabel[muted="true"] {{ color: {MUTED}; background: transparent; }}
    QLabel[value="true"] {{ font-size: 28px; font-weight: 600; background: transparent; }}
    QPushButton, QToolButton, QComboBox, QLineEdit {{
        background: {PANEL}; border: 1px solid {BORDER}; border-radius: 5px;
        min-height: 28px; padding: 3px 9px;
    }}
    QPushButton:hover, QToolButton:hover, QComboBox:hover {{ background: #2a2d31; }}
    QPushButton:disabled {{ color: #777b80; }}
    QPushButton[nav="true"] {{ text-align: left; background: transparent; border: 1px solid transparent; padding-left: 12px; }}
    QPushButton[nav="true"]:checked {{ background: #292b2e; border: 1px solid {BORDER}; }}
    QPushButton[primary="true"] {{ background: {ACCENT}; color: white; border-color: {ACCENT}; }}
    QLineEdit:focus, QComboBox:focus, QPushButton:focus {{ border: 1px solid {SURVIVOR}; }}
    QTableView {{ background: {BACKGROUND}; alternate-background-color: #1b1d20; border: 1px solid {BORDER}; gridline-color: {BORDER}; selection-background-color: #333a47; selection-color: {TEXT}; }}
    QHeaderView::section {{ background: {PANEL}; color: {MUTED}; border: none; border-bottom: 1px solid {BORDER}; padding: 8px; }}
    QScrollBar:vertical {{ background: {BACKGROUND}; width: 10px; }}
    QScrollBar::handle:vertical {{ background: #494c51; border-radius: 4px; min-height: 24px; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; }}
    QToolTip {{ background: {PANEL}; color: {TEXT}; border: 1px solid {BORDER}; padding: 4px; }}
    """
