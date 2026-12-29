"""The panel that edits whatever is selected on the label."""

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtGui import QFont, QFontMetrics
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDoubleSpinBox,
    QFontComboBox,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .document import ImageItem, TextItem
from .theme import Theme, icon


class PropertiesPanel(QStackedWidget):
    edited = Signal(str)  # Name of the changed property
    center_requested = Signal()
    fit_requested = Signal()
    delete_requested = Signal()
    spread_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._item: TextItem | ImageItem | None = None

        self.hint = QLabel(wordWrap=True)
        self.hint.setProperty("muted", True)
        nothing = QWidget()
        layout = QVBoxLayout(nothing)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.hint)
        self.spread_button = QPushButton("Spread evenly", toolTip="Center each one in an equal part of the label")
        self.spread_button.clicked.connect(self.spread_requested)
        layout.addWidget(self.spread_button, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addStretch()

        self.addWidget(nothing)
        self.addWidget(self._text_page())
        self.addWidget(self._image_page())
        self.show_item(None)

    def _text_page(self) -> QWidget:
        self.words = QPlainTextEdit(placeholderText="What should it say?")
        self.words.setAccessibleName("Words")
        self.words.setFixedHeight(2 * QFontMetrics(self.words.font()).lineSpacing() + 14)
        self.font_family = QFontComboBox()
        self.font_family.setAccessibleName("Font")
        self.font_family.setMinimumWidth(110)
        self.height_box = _box(0.8, 100, " mm", "Height of a capital letter")
        self.spacing = _box(-2, 10, " mm", "Extra space between letters")
        self.bold = _toggle("B", "Bold", "Ctrl+B")
        self.italic = _toggle("I", "Italic", "Ctrl+I")
        self.underline = _toggle("U", "Underline", "Ctrl+U")
        for button, change in ((self.bold, "setBold"), (self.italic, "setItalic"), (self.underline, "setUnderline")):
            font = QFont(button.font())
            getattr(font, change)(True)
            button.setFont(font)
        self.alignment = QButtonGroup(self)
        self.align_buttons = {}
        for name in ("left", "center", "right"):
            button = _toggle("", f"Align {name}")
            self.alignment.addButton(button)
            self.align_buttons[name] = button
        for name, tip, shortcut in (
            ("edges", "Justify: spread the words from edge to edge", "Ctrl+J"),
            ("justify", "Justify for cutting: center the words in equal pieces", "Ctrl+Shift+J"),
        ):
            button = _toggle("", tip, shortcut)
            self.alignment.addButton(button)
            self.align_buttons[name] = button

        style = QHBoxLayout()
        style.setSpacing(6)
        style.addWidget(self.font_family, 1)
        style.addWidget(self.height_box)
        for button in (self.bold, self.italic, self.underline):
            style.addWidget(button)
        actions = QHBoxLayout()
        actions.setSpacing(2)
        for button in self.align_buttons.values():
            actions.addWidget(button)
        actions.addSpacing(6)
        label = QLabel("Spacing")
        label.setProperty("muted", True)
        actions.addWidget(label)
        actions.addWidget(self.spacing)
        actions.addStretch()
        self._add_actions(actions)

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(self.words)
        layout.addLayout(style)
        layout.addLayout(actions)

        self.words.textChanged.connect(lambda: self._change("text", self.words.toPlainText()))
        self.font_family.currentFontChanged.connect(lambda font: self._change("font", font.family()))
        self.height_box.valueChanged.connect(lambda value: self._change("height", value))
        self.spacing.valueChanged.connect(lambda value: self._change("spacing", value))
        for name in ("bold", "italic", "underline"):
            getattr(self, name).toggled.connect(lambda on, name=name: self._change(name, on))
        for name, button in self.align_buttons.items():
            button.clicked.connect(lambda _=False, name=name: self._change("align", name))
        return page

    def _image_page(self) -> QWidget:
        self.image_width = _box(0.8, 500, " mm", "Width")
        self.image_height = _box(0.8, 100, " mm", "Height")
        self.shading = QCheckBox("Dotted shading, for photos")
        size = QHBoxLayout()
        size.setSpacing(6)
        for text, field in (("Width", self.image_width), ("Height", self.image_height)):
            label = QLabel(text)
            label.setProperty("muted", True)
            size.addWidget(label)
            size.addWidget(field)
            size.addSpacing(8)
        size.addStretch()
        actions = QHBoxLayout()
        actions.setSpacing(2)
        actions.addStretch()
        self._add_actions(actions)

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addLayout(size)
        layout.addWidget(self.shading)
        layout.addStretch()
        layout.addLayout(actions)

        self.image_width.valueChanged.connect(lambda value: self._scale_image("width", value))
        self.image_height.valueChanged.connect(lambda value: self._scale_image("height", value))
        self.shading.toggled.connect(lambda on: self._change("shading", on))
        return page

    def _add_actions(self, layout: QHBoxLayout) -> None:
        for text, tip, signal in (
            ("Center", "Center on the label", self.center_requested),
            ("Fit", "Make it as large as the safe area allows", self.fit_requested),
            ("Delete", "Remove it from the label (Delete)", self.delete_requested),
        ):
            button = QPushButton(text, flat=True, toolTip=tip)
            button.clicked.connect(signal)
            layout.addWidget(button)

    def set_theme(self, theme: Theme) -> None:
        for name, button in self.align_buttons.items():
            button.setIcon(icon(name, theme.panel if button.isChecked() else theme.text))
        self._theme = theme

    def show_item(self, item: TextItem | ImageItem | None, *, empty: bool = False, several: bool = False) -> None:
        self._item = item
        self.spread_button.setVisible(several)
        if item is None:
            if several:
                self.hint.setText(
                    "Several things are selected. Drag them together, spread them evenly, or press Delete."
                )
            elif empty:
                self.hint.setText("This label is empty. Add text, an icon or an image to start.")
            else:
                self.hint.setText("Click something on the label to change it.")
            self.setCurrentIndex(0)
            return
        # Showing a value must not look like the user changed it
        blockers = [QSignalBlocker(widget) for widget in self.findChildren(QWidget)]
        if isinstance(item, TextItem):
            if self.words.toPlainText() != item.text:
                self.words.setPlainText(item.text)
            self.font_family.setCurrentFont(QFont(item.font))
            self.height_box.setValue(item.height)
            self.spacing.setValue(item.spacing)
            for name in ("bold", "italic", "underline"):
                getattr(self, name).setChecked(getattr(item, name))
            self.align_buttons.get(item.align, self.align_buttons["left"]).setChecked(True)
            self.setCurrentIndex(1)
        else:
            self.image_width.setValue(item.width)
            self.image_height.setValue(item.height)
            self.shading.setChecked(item.shading)
            self.setCurrentIndex(2)
        del blockers
        if hasattr(self, "_theme"):
            self.set_theme(self._theme)

    def edit_words(self) -> None:
        self.words.setFocus()
        self.words.selectAll()

    def _change(self, name: str, value) -> None:
        if self._item is None or getattr(self._item, name, None) == value:
            return
        setattr(self._item, name, value)
        if name == "align":
            self.set_theme(self._theme)
        self.edited.emit(name)

    def _scale_image(self, name: str, value: float) -> None:
        """Change one side and keep the proportions."""
        if not isinstance(self._item, ImageItem):
            return
        factor = value / getattr(self._item, name)
        self._item.width *= factor
        self._item.height *= factor
        self.show_item(self._item)
        self.edited.emit(name)


def _box(low: float, high: float, suffix: str, tip: str) -> QDoubleSpinBox:
    box = QDoubleSpinBox(minimum=low, maximum=high, singleStep=0.1, decimals=1, suffix=suffix, toolTip=tip)
    box.setAccessibleName(tip)
    box.setFixedWidth(74)
    return box


def _toggle(text: str, tip: str, shortcut: str = "") -> QToolButton:
    button = QToolButton(text=text, checkable=True, toolTip=f"{tip} ({shortcut})" if shortcut else tip)
    button.setAccessibleName(tip)
    button.setFixedSize(26, 24)
    button.setStyleSheet("padding: 0")
    if shortcut:
        button.setShortcut(shortcut)
    return button
