"""Colors and icons for the light and dark appearance."""

from dataclasses import dataclass

from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

# Color never prints, so on the label it always marks something that belongs to the editor.
# The label stays white in both themes, and so does this color.
GUIDE = QColor("#B3205A")


@dataclass(frozen=True)
class Theme:
    dark: bool
    panel: str
    field: str
    text: str
    muted: str
    line: str
    backing: str  # The paper the labels sit on
    accent: str
    error: str
    error_text: str


LIGHT = Theme(False, "#F7F9FA", "#FFFFFF", "#172026", "#51626D", "#C2CDD4", "#BCCAD3", "#B3205A", "#FBE3E0", "#7A1C12")
DARK = Theme(True, "#20292F", "#303D46", "#E8EEF1", "#A9B8C1", "#4A5A65", "#3C4C57", "#C72E69", "#5A2621", "#FFDAD4")

_SCHEMES = {
    "system": Qt.ColorScheme.Unknown,
    "light": Qt.ColorScheme.Light,
    "dark": Qt.ColorScheme.Dark,
}


def request_theme(name: str) -> None:
    """Ask the system for matching window frames, and let "system" follow it from now on."""
    QApplication.styleHints().setColorScheme(_SCHEMES[name])


def _choose(name: str) -> Theme:
    if name == "system":
        return DARK if QApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark else LIGHT
    return DARK if name == "dark" else LIGHT


def apply_theme(app: QApplication, name: str) -> Theme:
    theme = _choose(name)
    palette = QPalette()
    role = QPalette.ColorRole
    for roles, color in (
        ((role.Window, role.Button, role.AlternateBase), theme.panel),
        ((role.Base, role.ToolTipBase), theme.field),
        ((role.WindowText, role.Text, role.ButtonText, role.ToolTipText, role.BrightText), theme.text),
        ((role.PlaceholderText,), theme.muted),
        ((role.Highlight, role.Accent), theme.accent),
        ((role.HighlightedText,), "#FFFFFF"),
        ((role.Mid, role.Dark), theme.line),
    ):
        for entry in roles:
            palette.setColor(entry, QColor(color))
    faded = QColor(theme.text)
    faded.setAlphaF(0.4)
    for entry in (role.WindowText, role.Text, role.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, entry, faded)
    app.setPalette(palette)
    app.setStyleSheet(_style_sheet(theme))
    return theme


def _style_sheet(theme: Theme) -> str:
    hover = "rgba(255,255,255,0.10)" if theme.dark else "rgba(23,32,38,0.08)"
    return f"""
    QToolButton, QPushButton[flat="true"] {{
        border: 0; border-radius: 4px; padding: 4px 8px; background: transparent; color: {theme.text};
    }}
    QPushButton[flat="true"] {{ padding: 4px 5px; }}
    QToolButton:hover, QPushButton[flat="true"]:hover {{ background: {hover}; }}
    QToolButton:checked {{ background: {theme.text}; color: {theme.panel}; }}
    QToolButton:focus, QPushButton[flat="true"]:focus {{ border: 1px solid {theme.accent}; padding: 3px 7px; }}
    QPushButton[flat="true"]:focus {{ padding: 3px 4px; }}
    QToolButton:disabled {{ color: {theme.muted}; }}
    QToolButton::menu-indicator {{ image: none; }}
    #roll {{ background: {theme.backing}; }}
    #roll QToolButton[add="true"] {{ background: {theme.panel}; }}
    #roll QToolButton[add="true"]:hover {{ background: {theme.field}; }}
    QLabel[muted="true"] {{ color: {theme.muted}; }}
    QLabel[heading="true"] {{ font-weight: 600; }}
    #print {{
        background: {theme.accent}; color: white; border: 1px solid {theme.accent}; border-radius: 5px;
        font-weight: 600; padding: 6px 12px;
    }}
    #print:hover {{ border-color: {theme.text}; }}
    #print:focus {{ border: 2px solid {theme.text}; padding: 5px 11px; }}
    #print:disabled {{ background: {theme.line}; border-color: {theme.line}; color: {theme.muted}; }}
    #message {{ background: {theme.error}; }}
    #message QLabel, #message QToolButton {{ color: {theme.error_text}; }}
    #recentStrip {{ border-top: 1px solid {theme.line}; }}
    QToolButton[thumbnail="true"] {{ background: white; border: 1px solid {theme.line}; padding: 2px; }}
    QToolButton[thumbnail="true"]:hover, QToolButton[thumbnail="true"]:focus {{ border-color: {theme.accent}; }}
    QRadioButton::indicator {{
        width: 11px; height: 11px; border: 1px solid {theme.muted}; border-radius: 6px; background: {theme.field};
    }}
    QRadioButton::indicator:checked {{
        width: 5px; height: 5px; border: 4px solid {theme.accent}; background: white;
    }}
    #icons {{ background: white; }}
    #icons::item:hover {{ background: #E3EAEE; }}
    #icons::item:selected {{ background: #F1CBDA; }}
    """


_PATHS = {
    "undo": '<path d="M6 3 2.5 6.5 6 10M3 6.5h7.5a4 4 0 0 1 0 8H7"/>',
    "redo": '<path d="m12 3 3.5 3.5L12 10M15 6.5H7.5a4 4 0 0 0 0 8H11"/>',
    "settings": '<path d="M2 5h7M14 5h2M2 13h2M9 13h7"/><circle cx="11.5" cy="5" r="2.3"/>'
    '<circle cx="6.5" cy="13" r="2.3"/>',
    "light": '<circle cx="9" cy="9" r="3.2"/><path d="M9 1.5v2M9 14.5v2M1.5 9h2M14.5 9h2M3.7 3.7l1.4 1.4'
    'M12.9 12.9l1.4 1.4M14.3 3.7l-1.4 1.4M5.1 12.9l-1.4 1.4"/>',
    "dark": '<path d="M15 10.8A6.5 6.5 0 1 1 7.2 3a5.2 5.2 0 0 0 7.8 7.8Z"/>',
    "system": '<rect x="2" y="3" width="14" height="9.5" rx="1"/><path d="M6 15.5h6M9 12.5v3"/>',
    "print": '<path d="M5 6.5V2.5h8v4M5 13H2.5V6.5h13V13H13"/><path d="M5 10.5h8v5H5z"/>',
    "close": '<path d="m4.5 4.5 9 9M13.5 4.5l-9 9"/>',
    "previous": '<path d="M11 4 6 9l5 5"/>',
    "next": '<path d="m7 4 5 5-5 5"/>',
    "plus": '<path d="M9 3.5v11M3.5 9h11"/>',
    "delete": '<path d="M3 5h12M7 5V3h4v2M4.5 5l.8 10h7.4l.8-10"/>',
    "left": '<path d="M3 4h12M3 9h7M3 14h10"/>',
    "center": '<path d="M3 4h12M5.5 9h7M4 14h10"/>',
    "right": '<path d="M3 4h12M8 9h7M5 14h10"/>',
    "edges": '<path d="M3 4h12M3 9h12M3 14h12"/>',
    # Blocks in equal parts
    "justify": '<path d="M6.5 3v12M11.5 3v12" stroke-dasharray="1.5 2.2"/>'
    '<path d="M2 9h2M8 9h2M14 9h2" stroke-width="2.6"/>',
}


def icon(name: str, color: str) -> QIcon:
    result = QIcon()
    result.addPixmap(_pixmap(name, color))
    result.addPixmap(_pixmap(name, color, 0.35), QIcon.Mode.Disabled)
    return result


def _pixmap(name: str, color: str, opacity: float = 1.0) -> QPixmap:
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 18 18" fill="none" stroke="{color}" '
        f'stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round" opacity="{opacity}">{_PATHS[name]}</svg>'
    )
    scale = 3  # Sharp on high resolution screens
    pixmap = QPixmap(QSize(18, 18) * scale)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(QByteArray(svg.encode())).render(painter)
    painter.end()
    pixmap.setDevicePixelRatio(scale)
    return pixmap
