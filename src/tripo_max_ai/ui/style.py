"""Visual tokens derived from the supplied Tripo Bridge 1.0.2 panel."""

CARD_BG = "#3a3a3a"
HEADER_BG = "#444444"
INPUT_BG = "#2c2c2c"
LOG_BG = "#1e1e1e"
BORDER = "#555555"
TEXT_MAIN = "#e0e0e0"
TEXT_DIM = "#9aa0a6"
ACCENT_BLUE = "#4c8bf5"
COLOR_DANGER = "#f43f5e"

STYLE = f"""
QWidget#TripoMaxAICard {{ background-color:{CARD_BG}; color:{TEXT_MAIN}; }}
QLabel {{ color:{TEXT_MAIN}; background:transparent; }}
QLabel[secondary="true"] {{ color:{TEXT_DIM}; }}
QLineEdit, QTextEdit, QComboBox {{
 background-color:{INPUT_BG}; border:1px solid {BORDER}; border-radius:4px;
 padding:4px 6px; color:{TEXT_MAIN};
}}
QPushButton {{
 background-color:{INPUT_BG}; border:1px solid {BORDER}; border-radius:4px;
 padding:4px 8px; color:{TEXT_DIM};
}}
QPushButton:hover {{ background-color:{HEADER_BG}; color:#ffffff; }}
QPushButton:disabled {{ color:#747474; border-color:#484848; }}
QPushButton[primary="true"] {{ color:{TEXT_MAIN}; border-color:{ACCENT_BLUE}; }}
QTabBar::tab {{ background:{INPUT_BG}; color:{TEXT_DIM}; padding:6px 8px; border:1px solid {BORDER}; }}
QTabBar::tab:selected {{ background:{HEADER_BG}; color:{TEXT_MAIN}; border-bottom:2px solid {ACCENT_BLUE}; }}
QProgressBar {{ border:none; background:{INPUT_BG}; height:2px; }}
QProgressBar::chunk {{ background:{ACCENT_BLUE}; }}
QPlainTextEdit, QTreeWidget {{ background:{LOG_BG}; color:{TEXT_DIM}; border:1px solid #333333; border-radius:4px; }}
QHeaderView::section {{ background:{HEADER_BG}; color:{TEXT_MAIN}; border:none; padding:4px; }}
QScrollArea {{ border:none; background:{CARD_BG}; }}
QScrollArea > QWidget > QWidget {{ background:{CARD_BG}; }}
QToolButton#TripoMaxAIHelp {{ color:{TEXT_DIM}; background:transparent; border:1px solid transparent; border-radius:4px; padding:3px; }}
QToolButton#TripoMaxAIHelp:hover {{ background:{HEADER_BG}; border-color:{BORDER}; }}
QToolButton#TripoMaxAIHelp:focus {{ border-color:{ACCENT_BLUE}; }}
QFrame[divider="true"] {{ background:{BORDER}; border:none; max-height:1px; }}
"""

STYLE += f"""
QTabBar#TripoGenerationTypes::tab {{ padding:6px 4px; border-radius:6px; border:1px solid {BORDER}; }}
QTabBar#TripoGenerationTypes::tab:selected {{ background:{TEXT_MAIN}; color:{LOG_BG}; border-color:{TEXT_MAIN}; }}
QLabel#TripoReferencePreview {{ background:{INPUT_BG}; border:1px dashed {BORDER}; border-radius:8px; }}
QGroupBox {{ border:1px solid {BORDER}; border-radius:8px; margin-top:7px; padding:6px 4px 4px; color:{TEXT_MAIN}; }}
QGroupBox::title {{ subcontrol-origin:margin; left:10px; padding:0 4px; }}
"""

STYLE += """
QWidget#TripoMaxAICard { background:#252729; }
QListWidget#TripoNavigation { background:#1b1d1f; border:none; border-radius:8px; outline:0; }
QListWidget#TripoNavigation::item { color:#e2e2e2; padding:2px 0; border-bottom:1px solid #2b2d30; }
QListWidget#TripoNavigation::item:selected { color:#ffe000; background:#292c2f; border-left:3px solid #ffe000; }
QListWidget#TripoNavigation::item:hover { background:#303236; }
QPushButton[primary="true"] { background:#ffe000; color:#171717; border:1px solid #ffe000; border-radius:16px; padding:6px 10px; }
QPushButton[primary="true"]:hover { background:#ffeb55; }
QPushButton[primary="true"]:disabled { background:#3b3d40; color:#777; border-color:#3b3d40; }
"""
