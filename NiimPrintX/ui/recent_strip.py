"""The "Print again" list along the bottom of the window."""

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QMenu, QScrollArea, QToolButton, QWidget

from NiimPrintX.nimmy.models import MODELS

from .document import Document
from .render import render_label
from .settings_dialog import size_text
from .theme import Theme, icon

THUMBNAIL_HEIGHT = 30


class RecentStrip(QFrame):
    open_requested = Signal(object)
    print_requested = Signal(object)
    remove_requested = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("recentStrip")
        heading = QLabel("Print again")
        heading.setProperty("heading", True)
        self.scroll = QScrollArea(widgetResizable=True, frameShape=QFrame.Shape.NoFrame)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setFixedHeight(THUMBNAIL_HEIGHT + 26)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 4, 12, 0)
        layout.setSpacing(12)
        layout.addWidget(heading)
        layout.addWidget(self.scroll, 1)

    def show_entries(self, entries: list[Document], theme: Theme) -> None:
        content = QWidget()
        row = QHBoxLayout(content)
        row.setContentsMargins(0, 2, 0, 2)
        row.setSpacing(10)
        if not entries:
            hint = QLabel("Labels you print show up here.")
            hint.setProperty("muted", True)
            row.addWidget(hint)
        for entry in entries:
            row.addLayout(self._entry(entry, theme))
        row.addStretch()
        self.scroll.setWidget(content)

    def _entry(self, entry: Document, theme: Theme) -> QHBoxLayout:
        name = entry.labels[0].title
        picture = render_label(entry.labels[0], MODELS[entry.printer], entry.size, smooth=True)
        pixmap = QPixmap.fromImage(picture)
        width = min(140, round(THUMBNAIL_HEIGHT * picture.width() / picture.height()))

        thumbnail = QToolButton(icon=QIcon(pixmap), iconSize=QSize(width, THUMBNAIL_HEIGHT))
        thumbnail.setProperty("thumbnail", True)
        thumbnail.setToolTip(f"Open {name} ({size_text(entry.size)})")
        thumbnail.setAccessibleName(f"Open {name}")
        thumbnail.clicked.connect(lambda: self.open_requested.emit(entry))
        thumbnail.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        thumbnail.customContextMenuRequested.connect(lambda point: self._menu(entry, thumbnail.mapToGlobal(point)))

        button = QToolButton(icon=icon("print", theme.text))
        button.setToolTip(f"Print {name} again")
        button.setAccessibleName(f"Print {name} again")
        button.clicked.connect(lambda: self.print_requested.emit(entry))

        layout = QHBoxLayout()
        layout.setSpacing(2)
        layout.addWidget(thumbnail)
        layout.addWidget(button)
        return layout

    def _menu(self, entry: Document, position) -> None:
        menu = QMenu(self)
        menu.addAction("Open", lambda: self.open_requested.emit(entry))
        menu.addAction("Print", lambda: self.print_requested.emit(entry))
        menu.addAction("Remove from list", lambda: self.remove_requested.emit(entry))
        menu.exec(position)
