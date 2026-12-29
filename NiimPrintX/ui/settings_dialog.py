"""The settings window. Changes apply and are saved right away."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFontComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
)

from NiimPrintX.nimmy.models import MODELS

from .settings import Settings

THEME_NAMES = (("system", "Match system"), ("light", "Light"), ("dark", "Dark"))


def size_text(size: tuple[float, float] | list) -> str:
    return f"{size[0]:g} × {size[1]:g} mm"


def printer_names() -> list[tuple[str, str]]:
    """Models the GUI can design labels for."""
    return [(key, model.name.replace("_", "-")) for key, model in MODELS.items() if model.sizes]


class SettingsDialog(QDialog):
    changed = Signal()
    test_label_requested = Signal(str)

    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle("Settings")

        self.auto_connect = QCheckBox("Connect to my last printer", checked=settings.auto_connect)
        self.reopen_last = QCheckBox("Reopen the label I was working on", checked=settings.reopen_last)
        self.show_recent = QCheckBox("Show recently printed labels", checked=settings.show_recent)

        self.printer = QComboBox()
        for key, name in printer_names():
            self.printer.addItem(name, key)
        self.printer.setCurrentIndex(self.printer.findData(settings.printer))
        self.size = QComboBox()
        self._fill_sizes()
        self.font_family = QFontComboBox(currentFont=QFont(settings.font))
        self.margin = _millimetres(0, 5, settings.margin)

        self.position_note = QLabel(wordWrap=True)
        self.along = _millimetres(-5, 5)
        self.across = _millimetres(-5, 5)
        self._show_offsets()
        test = QPushButton("Print test label")

        self.themes = QButtonGroup(self)
        theme_row = QHBoxLayout()
        theme_row.setSpacing(18)
        for key, name in THEME_NAMES:
            button = QRadioButton(name, checked=settings.theme == key)
            button.setProperty("theme", key)
            self.themes.addButton(button)
            theme_row.addWidget(button)
        theme_row.addStretch()

        startup = QVBoxLayout()
        for box in (self.auto_connect, self.reopen_last, self.show_recent):
            startup.addWidget(box)

        defaults = QGridLayout()
        defaults.setHorizontalSpacing(12)
        for column, (text, field) in enumerate((("Printer", self.printer), ("Size", self.size))):
            _add_field(defaults, 0, column, text, field)
        for column, (text, field) in enumerate((("Font", self.font_family), ("Safe margin", self.margin))):
            _add_field(defaults, 2, column, text, field)
        defaults.setColumnStretch(0, 1)
        defaults.setColumnStretch(1, 1)

        position = QGridLayout()
        position.setHorizontalSpacing(12)
        position.addWidget(self.position_note, 0, 0, 1, 3)
        _add_field(position, 1, 0, "Along label", self.along)
        _add_field(position, 1, 1, "Across label", self.across)
        position.addWidget(test, 2, 2)
        position.setColumnStretch(2, 1)

        layout = QGridLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setHorizontalSpacing(24)
        layout.setVerticalSpacing(18)
        layout.setColumnStretch(1, 1)
        sections = (
            ("Appearance", theme_row),
            ("Starting up", startup),
            ("New labels", defaults),
            ("Print position", position),
        )
        for row, (text, content) in enumerate(sections):
            heading = QLabel(text)
            heading.setProperty("heading", True)
            layout.addWidget(heading, row, 0, Qt.AlignmentFlag.AlignTop)
            layout.addLayout(content, row, 1)
        note = QLabel("Changes save as you make them.")
        note.setProperty("muted", True)
        done = QPushButton("Done", default=True)
        done.clicked.connect(self.accept)
        footer = QHBoxLayout()
        footer.addWidget(note)
        footer.addStretch()
        footer.addWidget(done)
        layout.addLayout(footer, len(sections), 0, 1, 2)
        self.setFixedWidth(500)

        self.printer.currentIndexChanged.connect(self._printer_changed)
        for box in (self.auto_connect, self.reopen_last, self.show_recent):
            box.toggled.connect(self._apply)
        self.size.currentIndexChanged.connect(self._apply)
        self.font_family.currentFontChanged.connect(self._apply)
        for box in (self.margin, self.along, self.across):
            box.valueChanged.connect(self._apply)
        self.themes.buttonToggled.connect(self._apply)
        test.clicked.connect(lambda: self.test_label_requested.emit(self.printer.currentData()))

    def _fill_sizes(self) -> None:
        self.size.clear()
        for size in MODELS[self.printer.currentData()].sizes:
            self.size.addItem(size_text(size), list(size))
        self.size.setCurrentIndex(max(0, self.size.findText(size_text(self.settings.size))))

    def _show_offsets(self) -> None:
        along, across = self.settings.offset(self.printer.currentData())
        self.along.setValue(along)
        self.across.setValue(across)
        self.position_note.setText(
            f"If prints land off center, enter how far to move them. Negative values move the print toward the "
            f"start or the top of the label. Saved for the {self.printer.currentText()}."
        )

    def _printer_changed(self) -> None:
        for box in (self.size, self.along, self.across):
            box.blockSignals(True)
        self._fill_sizes()
        self._show_offsets()
        for box in (self.size, self.along, self.across):
            box.blockSignals(False)
        self._apply()

    def _apply(self) -> None:
        settings = self.settings
        settings.auto_connect = self.auto_connect.isChecked()
        settings.reopen_last = self.reopen_last.isChecked()
        settings.show_recent = self.show_recent.isChecked()
        settings.printer = self.printer.currentData()
        settings.size = list(self.size.currentData())
        settings.font = self.font_family.currentFont().family()
        settings.margin = self.margin.value()
        settings.offsets[settings.printer] = [self.along.value(), self.across.value()]
        settings.theme = self.themes.checkedButton().property("theme")
        settings.save()
        self.changed.emit()


def _millimetres(low: float, high: float, value: float = 0) -> QDoubleSpinBox:
    return QDoubleSpinBox(minimum=low, maximum=high, singleStep=0.1, decimals=1, suffix=" mm", value=value)


def _add_field(grid: QGridLayout, row: int, column: int, text: str, field) -> None:
    label = QLabel(text)
    label.setProperty("muted", True)
    label.setBuddy(field)
    field.setAccessibleName(text)
    grid.addWidget(label, row, column)
    grid.addWidget(field, row + 1, column)
