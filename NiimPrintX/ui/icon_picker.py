"""Dialog to choose one of the icons that come with the program."""

import re
from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
)

ICON_FOLDER = Path(__file__).resolve().parent / "icons"
ALL = "All icons"


def icon_name(path: Path) -> str:
    """Readable name from file names such as "022-tag-black-shape.png"."""
    return re.sub(r"^\d+-", "", path.stem).replace("-black-shape", "").replace("-", " ").replace("_", " ").strip()


class IconPicker(QDialog):
    chosen = Signal(Path)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Add icon")
        self.resize(440, 380)

        self.search = QLineEdit(placeholderText="Find an icon", clearButtonEnabled=True)
        self.category = QComboBox()
        self.category.addItem(ALL)
        self.category.setAccessibleName("Category")

        self.icons = QListWidget(objectName="icons")
        self.icons.setViewMode(QListView.ViewMode.IconMode)
        self.icons.setIconSize(QSize(40, 40))
        self.icons.setGridSize(QSize(56, 56))
        self.icons.setMovement(QListView.Movement.Static)
        self.icons.setResizeMode(QListView.ResizeMode.Adjust)
        self.icons.setUniformItemSizes(True)

        for folder in sorted(entry for entry in ICON_FOLDER.iterdir() if entry.is_dir()):
            self.category.addItem(folder.name.capitalize(), folder.name)
            for preview in sorted((folder / "50x50").glob("*.png")):
                name, original = icon_name(preview), folder / "original" / preview.name
                item = QListWidgetItem(QIcon(str(preview)), "")
                item.setToolTip(name)
                item.setData(Qt.ItemDataRole.AccessibleTextRole, name)
                item.setData(Qt.ItemDataRole.UserRole, (folder.name, name, original))
                self.icons.addItem(item)

        self.empty = QLabel("No icon matches. Try a shorter word or another category.")
        self.empty.setProperty("muted", True)
        self.empty.hide()

        top = QHBoxLayout()
        top.addWidget(self.search, 1)
        top.addWidget(self.category)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.addLayout(top)
        layout.addWidget(self.empty)
        layout.addWidget(self.icons, 1)

        self.search.textChanged.connect(self._filter)
        self.category.currentIndexChanged.connect(self._filter)
        self.icons.itemClicked.connect(self._choose)
        self.icons.itemActivated.connect(self._choose)

    def _filter(self) -> None:
        words = self.search.text().lower().split()
        folder = self.category.currentData()
        found = False
        for row in range(self.icons.count()):
            item = self.icons.item(row)
            category, name, _ = item.data(Qt.ItemDataRole.UserRole)
            visible = (not folder or folder == category) and all(word in f"{name.lower()} {category}" for word in words)
            item.setHidden(not visible)
            found = found or visible
        self.empty.setVisible(not found)

    def _choose(self, item: QListWidgetItem) -> None:
        if not self.isVisible():  # Enter and click can both report the same choice
            return
        self.accept()
        self.chosen.emit(item.data(Qt.ItemDataRole.UserRole)[2])
