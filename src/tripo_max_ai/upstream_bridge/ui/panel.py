"""
Dockable Qt panel for Tripo3D 3dsMax Bridge.

Compatible with PySide2 (Max 2022-2024) and PySide6 (Max 2025+).
Uses qtmax.GetQMaxMainWindow() to obtain the 3ds Max main window as parent.
"""

import os
from pathlib import Path

try:
    from PySide6 import QtWidgets, QtCore
    from PySide6.QtCore import Qt, QTimer, QSize, QUrl, QByteArray
    from PySide6.QtGui import QIcon, QDesktopServices, QPixmap, QPainter, QFont
    _PYSIDE6 = True
except ImportError:
    from PySide2 import QtWidgets, QtCore
    from PySide2.QtCore import Qt, QTimer, QSize, QUrl, QByteArray
    from PySide2.QtGui import QIcon, QDesktopServices, QPixmap, QPainter, QFont
    _PYSIDE6 = False

# QtSvg is a standard Max-bundled module; degrade gracefully if absent.
try:
    if _PYSIDE6:
        from PySide6.QtSvg import QSvgRenderer
    else:
        from PySide2.QtSvg import QSvgRenderer
    _HAS_QTSVG = True
except ImportError:
    QSvgRenderer = None
    _HAS_QTSVG = False

from ..core.status_manager import status, ConnectionState
from ..core import model_loader
from ..utils.logger import logger
from ..utils import version_compat
from ..i18n import tr

_panel_instance: "TripoPanel" = None
# In merged mode the panel's content widget lives inside TripoMaxAI's single
# dock.  The QDockWidget shell stays alive as the owner of the status.updated
# slot, but is never attached to the Max main window.
_embedded_content = None

TRIPO_STUDIO_URL = "https://studio.tripo3d.com/workspace/generate"
TUTORIAL_URL = "https://studio.tripo3d.com/help.html#api"

# ---------------------------------------------------------------------------
# Styles
# ---------------------------------------------------------------------------

# Card-style dark palette inspired by the Maya bridge panel.
CARD_BG      = "#3a3a3a"
HEADER_BG    = "#444444"
INPUT_BG     = "#2c2c2c"
LOG_BG       = "#1e1e1e"
BORDER       = "#555555"
DIVIDER      = "#444444"
TEXT_MAIN    = "#e0e0e0"
TEXT_DIM     = "#9aa0a6"
ACCENT_BLUE  = "#4c8bf5"

# Status / danger colors (single source for red accents).
COLOR_DANGER     = "#f43f5e"
DOT_CONNECTED    = "#10b981"
DOT_LISTENING    = "#ffcc00"
DOT_DISCONNECTED = COLOR_DANGER

# Font sizes kept for stylesheet widgets (inputs / log). Status labels use the
# Max application font instead — see _app_font / _set_label_font.
FS_SUB     = 16   # progress stylesheet
FS_BODY    = 17   # inputs / buttons
FS_LOG     = 14   # log box lines
FS_ICON    = 19   # tutorial (?) glyph

ROOT_STYLE = f"""
QWidget#TripoCard {{
    background-color: {CARD_BG};
    color: {TEXT_MAIN};
}}
QLabel {{ color: {TEXT_MAIN}; }}
"""

PROGRESS_STYLE = f"""
QProgressBar {{
    border: none;
    border-radius: 0px;
    background-color: {INPUT_BG};
    text-align: center;
    color: #ddd;
    font-size: {FS_SUB}px;
    height: 2px;
}}
QProgressBar::chunk {{
    background-color: {ACCENT_BLUE};
    border-radius: 0px;
}}
"""

INPUT_STYLE = f"""
QLineEdit {{
    background-color: {INPUT_BG};
    border: 1px solid {BORDER};
    border-radius: 4px;
    padding: 6px 8px;
    color: {TEXT_MAIN};
    font-size: {FS_BODY}px;
}}
"""

ICON_BTN_STYLE = f"""
QPushButton {{
    background-color: {INPUT_BG};
    border: 1px solid {BORDER};
    border-radius: 4px;
    padding: 6px 10px;
    color: {TEXT_DIM};
    font-size: {FS_BODY}px;
}}
QPushButton:hover {{
    background-color: {HEADER_BG};
    color: #ffffff;
}}
"""

TUTORIAL_BTN_STYLE = f"""
QPushButton {{
    background: transparent;
    border: none;
    color: {TEXT_DIM};
    font-size: {FS_ICON}px;
    font-weight: bold;
}}
QPushButton:hover {{ color: {DOT_CONNECTED}; }}
"""

LOG_BOX_STYLE = f"""
QPlainTextEdit {{
    background-color: {LOG_BG};
    border: 1px solid #333333;
    border-radius: 4px;
    color: {TEXT_DIM};
    font-family: Consolas, "Courier New", monospace;
    font-size: {FS_LOG}px;
}}
"""

CONNECTED_COLOR    = "#4caf50"
LISTENING_COLOR    = "#ffcc00"
DISCONNECTED_COLOR = COLOR_DANGER
ERROR_TEXT_COLOR   = COLOR_DANGER

# Icon semantic colors (lucide SVGs use stroke="currentColor").
ICON_COLOR      = TEXT_DIM      # neutral icons (titles, browse, open)
ICON_COLOR_WARN = COLOR_DANGER  # destructive action (clear cache)
ICON_SIZE       = 20            # rendered icon edge length (px)


def _app_font(delta_pt: int = 0) -> "QFont":
    """Host (3ds Max) UI font, optionally nudged by whole points.

    Avoid setPixelSize / stylesheet font-size:px — on Max HiDPI those land on
    fractional device pixels and look soft/blurry.
    """
    app = QtWidgets.QApplication.instance()
    font = QFont(app.font()) if app is not None else QFont()
    if delta_pt:
        if font.pointSize() > 0:
            font.setPointSize(max(1, font.pointSize() + delta_pt))
        elif font.pixelSize() > 0:
            # App font already in pixels (rare); keep integer steps only.
            font.setPixelSize(max(1, font.pixelSize() + delta_pt))
    try:
        font.setHintingPreference(QFont.PreferFullHinting)
    except Exception:
        pass
    return font


def _set_label_font(widget: "QtWidgets.QWidget", delta_pt: int = 0):
    """Apply the Max app font (crisp). delta_pt is a whole-point bump only."""
    widget.setFont(_app_font(delta_pt))


def _set_label_color(label: "QtWidgets.QLabel", color_hex: str):
    """Set text color without touching font size.

    Cached so we do not repolish on every status tick (repolish + px fonts was
    a major source of soft/blurry glyphs in Max HiDPI docks). A per-label
    color rule is required to override ROOT_STYLE's QLabel { color: ... }.
    """
    if getattr(label, "_tripo_fg", None) == color_hex:
        return
    label._tripo_fg = color_hex
    label.setStyleSheet(f"color: {color_hex}; background: transparent;")


def _icon_pixmap(name: str, color: str, size: int = ICON_SIZE) -> "QPixmap":
    """Render a lucide SVG icon (assets/icons/<name>.svg) tinted with *color*.

    Returns an empty QPixmap if QtSvg is unavailable or the file is missing,
    so callers can fall back to text labels safely.
    """
    if not _HAS_QTSVG:
        return QPixmap()
    try:
        icon_path = Path(__file__).parent.parent / "assets" / "icons" / f"{name}.svg"
        if not icon_path.exists():
            return QPixmap()
        svg = icon_path.read_text(encoding="utf-8")
        # lucide uses stroke="currentColor"; substitute the concrete color.
        svg = svg.replace("currentColor", color)
        renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        renderer.render(painter)
        painter.end()
        return pixmap
    except Exception as e:
        logger.warning(f"Failed to load icon '{name}': {e}")
        return QPixmap()


def _icon(name: str, color: str = ICON_COLOR, size: int = ICON_SIZE) -> "QIcon":
    """QIcon wrapper around _icon_pixmap for use on QPushButton."""
    return QIcon(_icon_pixmap(name, color, size))


# ---------------------------------------------------------------------------
# Panel widget
# ---------------------------------------------------------------------------

class TripoPanel(QtWidgets.QDockWidget):
    """
    Dockable panel attached to the 3ds Max main window.

    Shows:
    - A clickable logo linking to Tripo Studio
    - Connection status (connected / listening / disconnected + status dot)
    - Per-stage progress bar (receiving → extracting → importing)
    - A configurable cache directory (edit / open / clear)
    - A terminal-style log box
    """

    def __init__(self, parent=None):
        super().__init__("TripoMaxAI · 导入服务", parent)
        self.setObjectName("Tripo3DMaxBridgeDockPanel")
        self.setAllowedAreas(Qt.LeftDockWidgetArea | Qt.RightDockWidgetArea)
        self.setFeatures(
            QtWidgets.QDockWidget.DockWidgetMovable |
            QtWidgets.QDockWidget.DockWidgetFloatable |
            QtWidgets.QDockWidget.DockWidgetClosable
        )
        self._build_ui()
        # Subscribe to state changes
        status.updated.connect(self._refresh)
        # Initial render
        self._refresh()

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_ui(self):
        root = QtWidgets.QWidget()
        root.setObjectName("TripoCard")
        root.setStyleSheet(ROOT_STYLE)
        root.setMinimumWidth(320)
        layout = QtWidgets.QVBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # --- Body container (padding) ---
        body = QtWidgets.QWidget()
        body_layout = QtWidgets.QVBoxLayout(body)
        body_layout.setContentsMargins(16, 16, 16, 16)
        body_layout.setSpacing(16)
        layout.addWidget(body)

        # --- Logo (plain, clickable → opens Tripo Studio) ---
        logo_container = QtWidgets.QWidget()
        logo_container.setFixedHeight(96)
        logo_container.setCursor(Qt.PointingHandCursor)
        logo_container.setToolTip(tr("btn_open_studio"))
        # Route clicks via an event filter (see eventFilter) instead of
        # reassigning mousePressEvent — keeps the base implementation and avoids
        # a widget<->panel reference cycle from a self-capturing lambda.
        self._logo_container = logo_container
        logo_container.installEventFilter(self)
        logo_layout = QtWidgets.QVBoxLayout(logo_container)
        logo_layout.setContentsMargins(0, 0, 0, 0)
        logo_layout.setAlignment(Qt.AlignCenter)
        self.lbl_logo = QtWidgets.QLabel()
        self.lbl_logo.setAlignment(Qt.AlignCenter)
        self._set_logo_image()
        logo_layout.addWidget(self.lbl_logo)
        body_layout.addWidget(logo_container)

        # --- Connection status row (title + status + tutorial) ---
        conn_row = QtWidgets.QHBoxLayout()
        conn_row.setSpacing(8)

        conn_icon = QtWidgets.QLabel()
        conn_icon.setPixmap(_icon_pixmap("globe-check", ICON_COLOR))
        conn_row.addWidget(conn_icon)

        lbl_conn_title = QtWidgets.QLabel(tr("grp_connection"))
        _set_label_font(lbl_conn_title, delta_pt=1)
        _set_label_color(lbl_conn_title, TEXT_MAIN)
        conn_row.addWidget(lbl_conn_title)
        conn_row.addStretch()

        self.lbl_status_dot = QtWidgets.QLabel("●")
        _set_label_font(self.lbl_status_dot, delta_pt=2)
        _set_label_color(self.lbl_status_dot, DOT_DISCONNECTED)
        self.lbl_status = QtWidgets.QLabel(tr("status_disconnected"))
        # Native Max font (no px override) — keeps Disconnected crisp on HiDPI.
        _set_label_font(self.lbl_status, delta_pt=0)
        _set_label_color(self.lbl_status, DISCONNECTED_COLOR)
        self.lbl_status.setSizePolicy(
            QtWidgets.QSizePolicy.Fixed, QtWidgets.QSizePolicy.Preferred
        )
        conn_row.addWidget(self.lbl_status_dot)
        conn_row.addWidget(self.lbl_status)

        if TUTORIAL_URL:
            divider = QtWidgets.QLabel()
            divider.setFixedSize(1, 12)
            divider.setStyleSheet(f"background-color: {BORDER};")
            conn_row.addSpacing(2)
            conn_row.addWidget(divider)
            conn_row.addSpacing(2)
            self.btn_tutorial = QtWidgets.QPushButton()
            self.btn_tutorial.setIcon(_icon("circle-help", ICON_COLOR))
            self.btn_tutorial.setToolTip(tr("btn_tutorial"))
            self.btn_tutorial.setCursor(Qt.PointingHandCursor)
            self.btn_tutorial.setFixedWidth(32)
            self.btn_tutorial.setStyleSheet(TUTORIAL_BTN_STYLE)
            self.btn_tutorial.clicked.connect(self._open_tutorial)
            conn_row.addWidget(self.btn_tutorial)

        body_layout.addLayout(conn_row)

        # Port / error line sits on its own full-width row so long messages
        # (e.g. port-in-use) can wrap clearly instead of being crushed beside
        # the status chip — which looked blurry on HiDPI Max UIs.
        self.lbl_client = QtWidgets.QLabel("")
        self.lbl_client.setWordWrap(True)
        self.lbl_client.setTextInteractionFlags(Qt.TextSelectableByMouse)
        _set_label_font(self.lbl_client, delta_pt=0)
        _set_label_color(self.lbl_client, TEXT_DIM)
        body_layout.addWidget(self.lbl_client)

        # --- Progress (label + percent, thin bar) ---
        prog_box = QtWidgets.QVBoxLayout()
        prog_box.setSpacing(4)
        prog_head = QtWidgets.QHBoxLayout()
        self.lbl_stage = QtWidgets.QLabel(tr("grp_progress"))
        _set_label_font(self.lbl_stage, delta_pt=0)
        _set_label_color(self.lbl_stage, TEXT_DIM)
        self.lbl_percent = QtWidgets.QLabel("0%")
        _set_label_font(self.lbl_percent, delta_pt=0)
        _set_label_color(self.lbl_percent, TEXT_DIM)
        prog_head.addWidget(self.lbl_stage)
        prog_head.addStretch()
        prog_head.addWidget(self.lbl_percent)
        self.progress_bar = QtWidgets.QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setStyleSheet(PROGRESS_STYLE)
        prog_box.addLayout(prog_head)
        prog_box.addSpacing(6)
        prog_box.addWidget(self.progress_bar)
        prog_box.addSpacing(6)
        body_layout.addLayout(prog_box)

        # --- Cache settings (divider + collapsible header + inline input) ---
        body_layout.addWidget(self._make_divider())

        # Collapsible header: arrow + icon + title (click to expand/collapse).
        cache_head_widget = QtWidgets.QWidget()
        cache_head_widget.setCursor(Qt.PointingHandCursor)
        cache_head = QtWidgets.QHBoxLayout(cache_head_widget)
        cache_head.setContentsMargins(0, 0, 0, 0)
        cache_head.setSpacing(6)
        self.lbl_cache_arrow = QtWidgets.QLabel("▸")  # ▸ collapsed
        _set_label_font(self.lbl_cache_arrow, delta_pt=0)
        _set_label_color(self.lbl_cache_arrow, TEXT_DIM)
        cache_icon = QtWidgets.QLabel()
        cache_icon.setPixmap(_icon_pixmap("hard-drive", ICON_COLOR))
        lbl_cache_title = QtWidgets.QLabel(tr("grp_cache_dir"))
        _set_label_font(lbl_cache_title, delta_pt=1)
        _set_label_color(lbl_cache_title, TEXT_MAIN)
        cache_head.addWidget(self.lbl_cache_arrow)
        cache_head.addWidget(cache_icon)
        cache_head.addWidget(lbl_cache_title)
        cache_head.addStretch()
        self._cache_head_widget = cache_head_widget
        cache_head_widget.installEventFilter(self)
        body_layout.addWidget(cache_head_widget)

        # Collapsible content: path input + edit/open + clear (hidden by default).
        self.cache_body = QtWidgets.QWidget()
        cache_body_layout = QtWidgets.QVBoxLayout(self.cache_body)
        cache_body_layout.setContentsMargins(0, 6, 0, 0)
        cache_body_layout.setSpacing(6)

        cache_input_row = QtWidgets.QHBoxLayout()
        cache_input_row.setSpacing(4)
        self.edit_cache_dir = QtWidgets.QLineEdit()
        self.edit_cache_dir.setReadOnly(True)
        self.edit_cache_dir.setStyleSheet(INPUT_STYLE)
        self.btn_browse = QtWidgets.QPushButton()
        self.btn_browse.setIcon(_icon("square-pen", ICON_COLOR))
        self.btn_browse.setToolTip(tr("btn_browse"))
        self.btn_open_dir = QtWidgets.QPushButton()
        self.btn_open_dir.setIcon(_icon("folder-open", ICON_COLOR))
        self.btn_open_dir.setToolTip(tr("btn_open_dir"))
        for _b in (self.btn_browse, self.btn_open_dir):
            _b.setCursor(Qt.PointingHandCursor)
            _b.setStyleSheet(ICON_BTN_STYLE)
            _b.setFixedWidth(42)
        # Clear button: icon-only, separated from edit/open by a divider.
        self.btn_clear_cache = QtWidgets.QPushButton()
        # This icon's artwork sits inside a large 1024 viewBox with padding, so
        # render + display it larger than the neutral lucide icons to match.
        self.btn_clear_cache.setIcon(_icon("clean", ICON_COLOR_WARN, size=ICON_SIZE + 6))
        self.btn_clear_cache.setIconSize(QSize(ICON_SIZE + 6, ICON_SIZE + 6))
        self.btn_clear_cache.setCursor(Qt.PointingHandCursor)
        self.btn_clear_cache.setStyleSheet(ICON_BTN_STYLE)
        self.btn_clear_cache.setToolTip(tr("btn_clear_cache"))
        self.btn_clear_cache.setFixedWidth(42)

        clear_divider = QtWidgets.QLabel()
        clear_divider.setFixedWidth(1)
        clear_divider.setStyleSheet(f"background-color: {BORDER};")

        cache_input_row.addWidget(self.edit_cache_dir, 1)
        cache_input_row.addWidget(self.btn_open_dir)
        cache_input_row.addSpacing(8)
        cache_input_row.addWidget(clear_divider)
        cache_input_row.addSpacing(8)
        cache_input_row.addWidget(self.btn_browse)
        cache_input_row.addWidget(self.btn_clear_cache)
        cache_body_layout.addLayout(cache_input_row)

        self.cache_body.setVisible(False)  # collapsed by default
        body_layout.addWidget(self.cache_body)

        self.btn_browse.clicked.connect(self._browse_cache_dir)
        self.btn_open_dir.clicked.connect(self._open_cache_dir)
        self.btn_clear_cache.clicked.connect(self._clear_cache)
        self._refresh_cache_dir()

        # --- Logs (divider + title + terminal-style box) ---
        body_layout.addWidget(self._make_divider())
        log_head = QtWidgets.QHBoxLayout()
        log_head.setSpacing(6)
        log_icon = QtWidgets.QLabel()
        log_icon.setPixmap(_icon_pixmap("terminal", ICON_COLOR))
        lbl_log_title = QtWidgets.QLabel(tr("grp_last_message"))
        _set_label_font(lbl_log_title, delta_pt=1)
        _set_label_color(lbl_log_title, TEXT_MAIN)
        log_head.addWidget(log_icon)
        log_head.addWidget(lbl_log_title)
        log_head.addStretch()
        self.btn_clear_log = QtWidgets.QPushButton()
        self.btn_clear_log.setIcon(_icon("trash", ICON_COLOR))
        self.btn_clear_log.setIconSize(QSize(ICON_SIZE, ICON_SIZE))
        self.btn_clear_log.setCursor(Qt.PointingHandCursor)
        self.btn_clear_log.setStyleSheet(ICON_BTN_STYLE)
        self.btn_clear_log.setToolTip(tr("btn_clear_log"))
        self.btn_clear_log.setFixedWidth(42)
        self.btn_clear_log.clicked.connect(self._clear_log)
        log_head.addWidget(self.btn_clear_log)
        body_layout.addLayout(log_head)
        self.txt_log = QtWidgets.QPlainTextEdit()
        self.txt_log.setReadOnly(True)
        self.txt_log.setFixedHeight(120)
        self.txt_log.setMaximumBlockCount(500)
        self.txt_log.setStyleSheet(LOG_BOX_STYLE)
        body_layout.addWidget(self.txt_log)

        body_layout.addStretch()
        self.setWidget(root)

    def _clear_log(self):
        """Clear all log lines, then re-show the current connection state.

        Reset only the state marker: _last_state is cleared so the state line is
        re-emitted now, while _last_log_line is deliberately left intact so an
        unchanged status.last_log is not silently re-appended on the next refresh.
        """
        self.txt_log.clear()
        self._last_state = None
        self._log_state_change(status.state)

    @staticmethod
    def _state_log_text(state) -> str:
        if state == ConnectionState.CONNECTED:
            return tr("log_state_connected")
        if state == ConnectionState.LISTENING:
            return tr("log_state_listening")
        return tr("log_state_disconnected")

    def _log_state_change(self, state):
        """Append a log line whenever the connection state changes."""
        if state == getattr(self, "_last_state", None):
            return
        self._last_state = state
        self.txt_log.appendPlainText(self._state_log_text(state))

    def _make_divider(self) -> QtWidgets.QFrame:
        line = QtWidgets.QFrame()
        line.setFrameShape(QtWidgets.QFrame.HLine)
        line.setFrameShadow(QtWidgets.QFrame.Plain)
        line.setStyleSheet(f"color: {DIVIDER}; background-color: {DIVIDER}; max-height: 1px;")
        return line

    def _set_logo_image(self):
        """Display the TripoLogo.png in the panel."""
        try:
            assets_dir = Path(__file__).parent.parent / "assets"
            logo_path = assets_dir / "TripoLogo.png"
            if logo_path.exists():
                pixmap = QPixmap(str(logo_path))
                scaled = pixmap.scaledToWidth(160, Qt.SmoothTransformation)
                self.lbl_logo.setPixmap(scaled)
        except Exception as e:
            logger.error(f"Failed to load logo: {e}")

    # ------------------------------------------------------------------
    # Refresh (main thread, called via Qt Signal)
    # ------------------------------------------------------------------

    def _refresh(self):
        if status.state == ConnectionState.CONNECTED:
            self.lbl_status.setText(tr("status_connected"))
            _set_label_color(self.lbl_status, CONNECTED_COLOR)
            _set_label_color(self.lbl_status_dot, DOT_CONNECTED)
        elif status.state == ConnectionState.LISTENING:
            self.lbl_status.setText(tr("status_listening"))
            _set_label_color(self.lbl_status, LISTENING_COLOR)
            _set_label_color(self.lbl_status_dot, DOT_LISTENING)
        else:
            self.lbl_status.setText(tr("status_disconnected"))
            _set_label_color(self.lbl_status, DISCONNECTED_COLOR)
            _set_label_color(self.lbl_status_dot, DOT_DISCONNECTED)

        # Log every connection-state transition (including the first refresh).
        self._log_state_change(status.state)

        # Port line must match connection state: never claim "Server running"
        # while Disconnected (e.g. first open before bind, or port-in-use).
        if status.server_error:
            self.lbl_client.setText(status.server_error)
            self.lbl_client.setToolTip(status.server_error)
            _set_label_color(self.lbl_client, ERROR_TEXT_COLOR)
        elif status.state in (ConnectionState.LISTENING, ConnectionState.CONNECTED):
            port = status.server_address.split(":")[-1]
            text = tr("server_port_info", port=port)
            self.lbl_client.setText(text)
            self.lbl_client.setToolTip(text)
            _set_label_color(self.lbl_client, TEXT_DIM)
        else:
            self.lbl_client.setText("")
            self.lbl_client.setToolTip("")
            _set_label_color(self.lbl_client, TEXT_DIM)

        stage = status.progress_stage
        pct   = int(status.progress * 100)

        if stage and stage != "done":
            self.lbl_stage.setText(tr(f"stage_{stage}"))
        elif stage == "done":
            self.lbl_stage.setText(tr("stage_done"))
        else:
            self.lbl_stage.setText(tr("grp_progress"))

        self.progress_bar.setValue(pct)
        self.lbl_percent.setText(f"{pct}%")

        # Terminal-style log: append each new message as a line (dedup consecutive).
        msg = status.last_log[:140]
        if msg and msg != getattr(self, "_last_log_line", None):
            self._last_log_line = msg
            self.txt_log.appendPlainText(msg)

    # ------------------------------------------------------------------
    # Event routing (clicks on non-button widgets)
    # ------------------------------------------------------------------

    def eventFilter(self, obj, event):
        """Route left-clicks on the logo / cache header to their handlers.

        Using an event filter instead of reassigning each widget's
        mousePressEvent keeps Qt's base behavior intact and avoids a
        widget<->panel reference cycle. Only a left-button release whose
        position is still inside the widget counts as a click (matching normal
        button semantics). Delegates to super().eventFilter() so Qt's default
        handling is preserved; the return value reflects what the base class
        decides (normally False, allowing the event to propagate).
        """
        if (event.type() == QtCore.QEvent.MouseButtonRelease
                and event.button() == Qt.LeftButton
                and obj.rect().contains(event.pos())):
            if obj is getattr(self, "_logo_container", None):
                self._open_studio()
            elif obj is getattr(self, "_cache_head_widget", None):
                self._toggle_cache_section()
        return super().eventFilter(obj, event)

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    def _open_studio(self):
        try:
            from ...ui.studio_url_router import open_studio_url
        except ImportError:
            QDesktopServices.openUrl(QUrl(TRIPO_STUDIO_URL))
        else:
            open_studio_url(TRIPO_STUDIO_URL, self)

    def _open_tutorial(self):
        QDesktopServices.openUrl(QUrl(TUTORIAL_URL))

    def _toggle_cache_section(self):
        """Expand/collapse the cache settings section."""
        expanded = not self.cache_body.isVisible()
        self.cache_body.setVisible(expanded)
        self.lbl_cache_arrow.setText("▾" if expanded else "▸")

    # ------------------------------------------------------------------
    # Cache directory
    # ------------------------------------------------------------------

    def _refresh_cache_dir(self):
        """Update the cache directory line edit from the persisted setting."""
        try:
            current = str(model_loader.get_cache_dir())
            self.edit_cache_dir.setText(current)
            self.edit_cache_dir.setToolTip(current)
        except Exception as e:
            logger.warning(f"Failed to read cache dir: {e}")

    def _browse_cache_dir(self):
        """Let the user pick a cache directory and persist it."""
        current = self.edit_cache_dir.text()
        chosen = QtWidgets.QFileDialog.getExistingDirectory(
            self, tr("grp_cache_dir"), current
        )
        if not chosen:
            return
        # Non-ASCII paths break FBX embedded-texture unpacking (.fbm), so reject
        # them up front with a clear hint rather than silently losing textures.
        if not chosen.isascii():
            status.set_log(tr("log_cache_dir_non_ascii"))
            return
        if model_loader.set_cache_dir(chosen):
            self._refresh_cache_dir()
            status.set_log(tr("log_cache_dir_set", path=str(model_loader.get_cache_dir())))
        else:
            status.set_log(tr("log_cache_dir_readonly"))

    def _open_cache_dir(self):
        """Open the cache directory in the OS file browser."""
        try:
            path = model_loader.get_cache_dir()
            path.mkdir(parents=True, exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        except Exception as e:
            logger.warning(f"Failed to open cache dir: {e}")

    def _clear_cache(self):
        """Clear cached transfer subdirectories after user confirmation."""
        reply = QtWidgets.QMessageBox.warning(
            self,
            tr("dlg_clear_confirm_title"),
            tr("dlg_clear_confirm_text"),
            QtWidgets.QMessageBox.Ok | QtWidgets.QMessageBox.Cancel,
            QtWidgets.QMessageBox.Cancel,
        )
        if reply != QtWidgets.QMessageBox.Ok:
            return
        count = model_loader.clear_cache()
        status.set_log(tr("log_cache_cleared", count=count))

    # ------------------------------------------------------------------
    # Close: hide rather than destroy (WS keeps running)
    # ------------------------------------------------------------------

    def closeEvent(self, event):
        self.hide()
        event.ignore()


def toggle_panel():
    """Toggle visibility of the bundled import-service panel (does not affect WS)."""
    global _panel_instance
    if _panel_instance is None:
        register(show=False)

    if _panel_instance.isVisible():
        logger.info("Toggling panel → hide")
        _panel_instance.hide()
    else:
        logger.info("Toggling panel → show")
        _panel_instance.show()
        _panel_instance.raise_()


# ---------------------------------------------------------------------------
# Menu Management
# ---------------------------------------------------------------------------
# CUI = Customize User Interface. Max 2025+ → CuiMenuMgr; older → menuMan.
# Unknown build: try CUI first, then menuMan. Uninstall always clears both.

_CUI_MENU_ID = "B7E4A91C-3F2D-4A8E-9C1B-5D6E7F8A9B0C"
_CUI_ACTION_ID = "C8F5B02D-4E3A-5B9F-0D2C-6E7F8A9B0C1D"
_CUI_CALLBACK_ID = "tripoBridgeCuiMenu"
_MACRO_CATEGORY = "TripoMaxAI"
_MACRO_NAME = "OpenTripoMaxAI"


def _max_attr(obj, *names):
    """Max Python exposes PascalCase and camelCase; take the first that exists."""
    if obj is None:
        return None
    for name in names:
        value = getattr(obj, name, None)
        if value is not None:
            return value
    return None


def _swallow(fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except Exception:
        pass


def _ensure_open_bridge_macro(rt):
    """Register / refresh the MacroScript that toggles the panel.

    The body must stay behaviourally identical to the persisted .mcr: a bare
    ``import tripo_max_ai`` fails after a restart because Max ignores .py
    startup files.  launcher.py seeds sys.path itself and registers on demand.
    """
    cmd = ('python.ExecuteFile ((getDir #userScripts) + '
           '"/tripo_max_ai/launcher.py")')
    rt.macros.new(
        _MACRO_CATEGORY,
        _MACRO_NAME,
        tr("menu_open_panel"),
        "TripoMaxAI",
        cmd,
    )


def _setup_menu_legacy(rt):
    """menuMan (Max 2022-2024): build the single menu AND persist it to disk.

    menuMan mutations are in-memory only.  The retired standalone plugin had
    its menu saved into MaxStartUI.mnux, so it survived restarts while ours did
    not.  See tripo_max_ai.menu_persistence for the API and the safety rules.
    Any persistence failure falls back to the historical in-memory behaviour,
    so the plugin still loads and this session still has a usable menu.
    """
    try:
        from tripo_max_ai import menu_persistence
        backup_root = (Path(str(rt.getDir(rt.name("userScripts"))))
                       / "TripoMaxAI_data" / menu_persistence.BACKUP_DIR_NAME)
        macro = menu_persistence.ensure_macro_file(rt, backup_root=str(backup_root))
        if not macro.get("ok"):
            logger.warning(f"TripoMaxAI macro file not persisted: {macro.get('errors')}")
        report = menu_persistence.persist_menu(rt, backup_root=str(backup_root))
        if report.get("ok"):
            logger.info("TripoMaxAI menu persisted to %s (backup %s) [%s]"
                        % (report.get("activeMenuFile"), report.get("backup"),
                           version_compat.describe()))
            return report
        logger.warning(f"TripoMaxAI menu persistence incomplete: {report.get('errors')}")
    except Exception as e:
        logger.warning(f"TripoMaxAI menu persistence unavailable, in-memory fallback: {e}")

    # Fallback: exactly the pre-fix behaviour.  No disk writes at all.
    menu_name = "TripoMaxAI"
    menu_man = rt.menuMan
    stale = menu_man.findMenu("Tripo Bridge")
    if stale:
        menu_man.unRegisterMenu(stale)
    existing = menu_man.findMenu(menu_name)
    if existing:
        menu_man.unRegisterMenu(existing)
    tripo_menu = menu_man.createMenu(menu_name)
    tripo_menu.addItem(menu_man.createActionItem(_MACRO_NAME, _MACRO_CATEGORY), -1)
    menu_man.getMainMenuBar().addItem(
        menu_man.createSubMenuItem(menu_name, tripo_menu), -1
    )
    menu_man.updateMenuBar()
    logger.info(f"Tripo Bridge menu created (legacy menuMan, in-memory fallback) [{version_compat.describe()}]")
    return {"ok": False, "fallback": True, "errors": ["menu persistence unavailable"]}


def _create_cui_macro_action(sub_menu, title: str):
    """Attach OpenBridge; 2026+ prefers CreateMacroScriptAction, else CreateAction."""
    attempts = [
        ("CreateMacroScriptAction", (_CUI_ACTION_ID, _MACRO_NAME, _MACRO_CATEGORY)),
        (
            "CreateAction",
            (_CUI_ACTION_ID, version_compat.MACRO_ACTION_TABLE_ID, f"{_MACRO_NAME}`{_MACRO_CATEGORY}"),
        ),
    ]
    if not version_compat.PREFER_CUI_MACROSCRIPT_ACTION():
        attempts.reverse()
    errors = []
    for name, args in attempts:
        fn = getattr(sub_menu, name, None)
        if fn is None:
            continue
        for kw in ({"title": title}, {}):
            try:
                fn(*args, **kw)
                return
            except TypeError as e:
                errors.append(f"{name}{kw}: {e}")
            except Exception as e:
                errors.append(f"{name}{kw}: {e}")
                break
    raise RuntimeError("; ".join(errors) or "Cui macro action creation failed")


def _cui_register_menus_callback():
    """#cuiRegisterMenus handler — the only place CUI menus may be created."""
    try:
        menu_mgr = version_compat.runtime().callbacks.notificationParam()
        if menu_mgr is None:
            logger.warning("cuiRegisterMenus fired without a menu manager")
            return
        getter = _max_attr(menu_mgr, "GetMenuById", "getMenuById")
        if getter is not None:
            try:
                if getter(_CUI_MENU_ID) is not None:
                    logger.info("Tripo Bridge Cui menu already present")
                    return
            except Exception:
                pass
        sub = menu_mgr.mainMenuBar.CreateSubMenu(_CUI_MENU_ID, "TripoMaxAI")
        _create_cui_macro_action(sub, tr("menu_open_panel"))
        logger.info(f"Tripo Bridge menu created (CuiMenuMgr) [{version_compat.describe()}]")
    except Exception as e:
        logger.warning(f"Failed to create Cui menu: {e}")


def _force_cui_menu_refresh(rt):
    """Reload the current CUI config so a late #cuiRegisterMenus callback runs."""
    mgr = getattr(rt, "CuiMenuMgr", None)
    get_cfg = _max_attr(mgr, "GetCurrentConfiguration", "getCurrentConfiguration")
    load_cfg = _max_attr(mgr, "LoadConfiguration", "loadConfiguration")
    if not get_cfg or not load_cfg:
        return
    try:
        cfg = get_cfg()
        if cfg:
            load_cfg(cfg)
            logger.info("Cui menu configuration reloaded to apply Tripo Bridge menu")
    except Exception as e:
        logger.warning(
            f"Could not refresh Cui menus now (menu will appear after Max restart): {e}"
        )


def _setup_menu_cui(rt):
    """CUI backend: #cuiRegisterMenus (Max 2025+)."""
    _swallow(rt.callbacks.removeScripts, id=rt.name(_CUI_CALLBACK_ID))
    rt.callbacks.addScript(
        rt.name("cuiRegisterMenus"),
        _cui_register_menus_callback,
        id=rt.name(_CUI_CALLBACK_ID),
    )
    _force_cui_menu_refresh(rt)
    logger.info(f"Tripo Bridge Cui menu callback registered [{version_compat.describe()}]")


def _remove_menu_cui(rt):
    _swallow(rt.callbacks.removeScripts, id=rt.name(_CUI_CALLBACK_ID))
    _swallow(_force_cui_menu_refresh, rt)


def _remove_menu_legacy(rt, names=("TripoMaxAI", "Tripo Bridge")):
    """Unregister menuMan menus.  ``names`` lets the one-time legacy
    uninstaller remove only "Tripo Bridge" without killing the merged
    plugin's own menu.
    """
    menu_man = getattr(rt, "menuMan", None)
    if menu_man is None:
        return
    removed = False
    for name in names:
        existing = menu_man.findMenu(name)
        if existing:
            menu_man.unRegisterMenu(existing)
            removed = True
    if removed:
        menu_man.updateMenuBar()


def _setup_menu():
    try:
        rt = version_compat.runtime()
        _ensure_open_bridge_macro(rt)
        if version_compat.USE_LEGACY_MENUMAN():
            _setup_menu_legacy(rt)
            return
        try:
            _setup_menu_cui(rt)
        except Exception as e:
            if version_compat.max_build() > 0:
                raise
            logger.warning(
                f"Cui menu setup failed on unknown build, falling back to menuMan: {e}"
            )
            _swallow(_remove_menu_cui, rt)
            _setup_menu_legacy(rt)
    except Exception as e:
        logger.warning(f"Failed to create menu: {e}")


def _remove_menu():
    """Clear CUI callback and menuMan. Unused backend is a no-op."""
    try:
        rt = version_compat.runtime()
        _swallow(_remove_menu_cui, rt)
        _swallow(_remove_menu_legacy, rt)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Register / unregister
# ---------------------------------------------------------------------------

def register(show: bool = False, register_menu: bool = True,
             attach: bool = True):
    """Create the dock panel; optionally create the menu/macro.

    In merged mode TripoMaxAI passes ``register_menu=False`` so there is only
    one menu in 3ds Max, and ``attach=False`` so the import-service UI does not
    become a second QDockWidget: ``embedded_content()`` hands its content to
    the single TripoMaxAI dock instead.  WebSocket lifecycle is owned by the
    package-level ``register()`` / ``unregister()``, not by panel visibility.
    """
    global _panel_instance

    try:
        import qtmax
        main_window = qtmax.GetQMaxMainWindow()
    except Exception as e:
        logger.warning(f"qtmax not available, panel will use no parent: {e}")
        main_window = None

    created = False
    if _panel_instance is None:
        _panel_instance = TripoPanel(main_window)
        if attach and main_window:
            main_window.addDockWidget(Qt.RightDockWidgetArea, _panel_instance)
        else:
            logger.info("Tripo3D panel shell created for embedding in the single TripoMaxAI dock")
        created = True
        logger.info("Tripo3D panel created")

    if show and _embedded_content is not None:
        # Embedded mode: the shell no longer owns a content widget.  Never show
        # an empty second dock; the single dock hosts the Import Service page.
        logger.info("Tripo3D panel is embedded; open the single dock's Import Service page instead")
    elif show:
        _panel_instance.show()
        _panel_instance.raise_()
    else:
        _panel_instance.hide()

    if register_menu:
        _setup_menu()
    logger.info(f"Tripo3D panel registered (visible={_panel_instance.isVisible()}, created={created})")


def embedded_content(parent=None):
    """Detach the panel's content widget for the single TripoMaxAI dock.

    Returns the same QWidget built by ``TripoPanel._build_ui()``.  The
    QDockWidget shell stays in ``_panel_instance`` so its ``status.updated``
    -> ``_refresh`` connection keeps driving those widgets; it is simply never
    added to the Max main window in merged mode.
    """
    global _panel_instance, _embedded_content
    if _embedded_content is not None:
        return _embedded_content
    if _panel_instance is None:
        _panel_instance = TripoPanel(None)
    content = _panel_instance.widget()
    if content is None:
        return None
    content.setParent(parent)
    _embedded_content = content
    return content


def unregister():
    # Always clear menus (including the retired standalone one); safe when
    # no panel was ever created.
    _remove_menu()
    global _panel_instance, _embedded_content
    if _embedded_content is not None:
        # The content widget belongs to the main dock now.  Retire only the
        # empty shell; its Python object owns the status refresh slot.
        try:
            status.updated.disconnect(_panel_instance._refresh)
        except Exception:
            pass
        _embedded_content = None
        shell = _panel_instance
        _panel_instance = None
        if shell:
            shell.hide()
            shell.deleteLater()
        logger.info("Tripo3D embedded panel shell released")
        return
    if _panel_instance:
        # Disconnect signal to avoid stale references
        try:
            status.updated.disconnect(_panel_instance._refresh)
        except Exception:
            pass

        parent = _panel_instance.parent()
        if parent and hasattr(parent, "removeDockWidget"):
            try:
                parent.removeDockWidget(_panel_instance)
            except Exception:
                pass

        _panel_instance.hide()
        _panel_instance.deleteLater()
        _panel_instance = None
        logger.info("Tripo3D panel unregistered")
