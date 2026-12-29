"""The main window."""

import copy
from pathlib import Path

from PIL import Image, ImageOps
from PySide6.QtCore import QSignalBlocker, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QGuiApplication, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from NiimPrintX.nimmy.models import MM_PER_INCH, MODELS, PrinterModel

from . import printer_service
from .canvas import RollView
from .document import Document, DocumentError, ImageItem, Label, TextItem
from .history import History, RecentLabels
from .icon_picker import IconPicker
from .printer_service import PrinterService
from .properties import PropertiesPanel
from .recent_strip import RecentStrip
from .render import alignment_label, pil_to_base64, place_text, print_image, render_label
from .settings import Settings, data_folder
from .settings_dialog import THEME_NAMES, SettingsDialog, printer_names, size_text
from .theme import apply_theme, icon, request_theme

FILE_FILTER = "Labels (*.niim)"
IMAGE_FILTER = "Images (*.png *.jpg *.jpeg *.bmp *.gif *.webp)"
MAX_IMAGE_PX = 2000  # Far more than any label needs, and keeps files small


class MainWindow(QMainWindow):
    def __init__(self, settings: Settings, service: PrinterService):
        super().__init__()
        self.settings = settings
        self.service = service
        self.path: Path | None = None
        self.document = self._new_document()
        self.index = 0
        self.history = History(self.document)
        self._saved_json = self.document.to_json()
        self.recent = RecentLabels(data_folder() / "recent.json")
        self._battery = None
        self._icon_picker: IconPicker | None = None

        self.setMinimumSize(620, 380)
        self.resize(760, 450)
        self.setAcceptDrops(True)
        self._create_actions()
        self._create_widgets()
        self._connect_signals()
        self.apply_settings()
        self._show_document()
        self._show_state()
        if settings.geometry:
            self.restoreGeometry(settings.geometry_bytes)

    # Building the window

    def _create_actions(self) -> None:
        def action(text, handler, shortcut=None):
            entry = QAction(text, self)
            entry.triggered.connect(lambda: handler())
            if shortcut:
                entry.setShortcut(QKeySequence(shortcut))
            self.addAction(entry)
            return entry

        keys = QKeySequence.StandardKey
        self.undo_action = action("Undo", self.undo, keys.Undo)
        self.redo_action = action("Redo", self.redo, keys.Redo)
        self.file_menu = QMenu(self)
        self.file_menu.addAction(action("New", self.new_file, keys.New))
        self.file_menu.addAction(action("Open…", self.open_file, keys.Open))
        self.file_menu.addSeparator()
        self.file_menu.addAction(action("Save", self.save_file, keys.Save))
        self.file_menu.addAction(action("Save as…", self.save_file_as, "Ctrl+Shift+S"))
        self.file_menu.addAction(action("Save label as picture…", self.export_picture))
        self.file_menu.addSeparator()
        self.file_menu.addAction(action("Quit", self.close, keys.Quit))
        action("Duplicate", self.duplicate_selected, "Ctrl+D")
        action("Print", self.print_label, keys.Print)
        action("Previous label", lambda: self.go_to_label(self.index - 1), "PgUp")
        action("Next label", lambda: self.go_to_label(min(self.index + 1, len(self.document.labels) - 1)), "PgDown")
        remove = QAction("Delete", self)
        remove.setShortcuts([QKeySequence("Delete"), QKeySequence("Backspace")])
        remove.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
        remove.triggered.connect(self.delete_selected)
        self.remove_action = remove

        self.theme_menu = QMenu(self)
        self.theme_actions = {}
        group = QActionGroup(self)
        for key, name in THEME_NAMES:
            entry = QAction(name, group, checkable=True)
            entry.triggered.connect(lambda _=False, key=key: self.set_theme(key))
            self.theme_menu.addAction(entry)
            self.theme_actions[key] = entry

    def _create_widgets(self) -> None:
        self.file_button = QToolButton(text="File", popupMode=QToolButton.ToolButtonPopupMode.InstantPopup)
        self.file_button.setMenu(self.file_menu)
        self.undo_button = QToolButton()
        self.undo_button.setDefaultAction(self.undo_action)
        self.redo_button = QToolButton()
        self.redo_button.setDefaultAction(self.redo_action)
        for button in (self.undo_button, self.redo_button):
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.printer_button = QToolButton()
        self.theme_button = QToolButton(popupMode=QToolButton.ToolButtonPopupMode.InstantPopup)
        self.theme_button.setMenu(self.theme_menu)
        self.settings_button = QToolButton(toolTip="Settings")
        self.settings_button.setAccessibleName("Settings")

        header = QHBoxLayout()
        header.setContentsMargins(6, 4, 6, 4)
        header.setSpacing(2)
        for button in (self.file_button, self.undo_button, self.redo_button):
            header.addWidget(button)
        header.addStretch()
        for button in (self.printer_button, self.theme_button, self.settings_button):
            header.addWidget(button)

        self.add_text_button = QToolButton(text="Add text")
        self.add_icon_button = QToolButton(text="Add icon")
        self.add_image_button = QToolButton(text="Add image")
        self.label_position = QLabel()
        self.previous_button = QToolButton(toolTip="Previous label (Page Up)")
        self.next_button = QToolButton(toolTip="Next label (Page Down)")
        self.add_label_button = QToolButton(toolTip="Add a copy of this label")
        self.delete_label_button = QToolButton(toolTip="Delete this label")
        self.view = RollView()
        self.view.addAction(self.remove_action)

        tools = QHBoxLayout()
        tools.setContentsMargins(12, 8, 8, 0)
        tools.setSpacing(6)
        for button in (self.add_text_button, self.add_icon_button, self.add_image_button):
            button.setProperty("add", True)
            tools.addWidget(button)
        tools.addStretch()
        self.cut_off_note = QLabel("Part of this won't print")
        self.cut_off_note.setProperty("heading", True)
        tools.addWidget(self.cut_off_note)
        tools.addStretch()
        tools.addWidget(self.label_position)
        for button in (self.previous_button, self.next_button, self.add_label_button, self.delete_label_button):
            button.setAccessibleName(button.toolTip())
            tools.addWidget(button)
        self.roll = QFrame(objectName="roll")
        roll_layout = QVBoxLayout(self.roll)
        roll_layout.setContentsMargins(0, 0, 0, 4)
        roll_layout.setSpacing(4)
        roll_layout.addLayout(tools)
        roll_layout.addWidget(self.view, 1)

        self.message = QFrame(objectName="message")
        self.message_text = QLabel(wordWrap=True)
        self.message_close = QToolButton(toolTip="Dismiss")
        self.message_close.setAccessibleName("Dismiss")
        message_layout = QHBoxLayout(self.message)
        message_layout.setContentsMargins(12, 4, 6, 4)
        message_layout.addWidget(self.message_text, 1)
        message_layout.addWidget(self.message_close)
        self.message.hide()

        self.properties = PropertiesPanel()
        self.properties.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        self.printer_choice = QComboBox()
        for key, name in printer_names():
            self.printer_choice.addItem(name, key)
        self.size_choice = QComboBox()
        self.copies = QSpinBox(minimum=1, maximum=100)
        self.density = QComboBox()
        self.print_button = QPushButton("Print label", objectName="print")
        self.print_all_button = QPushButton(flat=True)

        controls = QGridLayout()
        controls.setHorizontalSpacing(8)
        controls.setVerticalSpacing(6)
        for row, (left_text, left, right_text, right) in enumerate(
            (
                ("Printer", self.printer_choice, "Copies", self.copies),
                ("Label", self.size_choice, "Darkness", self.density),
            )
        ):
            for column, (text, field) in enumerate(((left_text, left), (right_text, right))):
                label = QLabel(text)
                label.setProperty("muted", True)
                label.setBuddy(field)
                field.setAccessibleName(text)
                controls.addWidget(label, row, column * 2)
                controls.addWidget(field, row, column * 2 + 1)
        controls.addWidget(self.print_all_button, 2, 0, 1, 2)
        controls.addWidget(self.print_button, 2, 2, 1, 2)
        controls.setColumnStretch(1, 1)

        panel = QHBoxLayout()
        panel.setContentsMargins(12, 10, 12, 8)
        panel.setSpacing(16)
        panel.addWidget(self.properties, 1)
        panel.addLayout(controls)

        self.recent_strip = RecentStrip()

        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addLayout(header)
        layout.addWidget(self.roll, 1)
        layout.addWidget(self.message)
        layout.addLayout(panel)
        layout.addWidget(self.recent_strip)
        self.setCentralWidget(central)

    def _connect_signals(self) -> None:
        self.add_text_button.clicked.connect(self.add_text)
        self.add_icon_button.clicked.connect(self.choose_icon)
        self.add_image_button.clicked.connect(self.choose_image)
        self.previous_button.clicked.connect(lambda: self.go_to_label(self.index - 1))
        self.next_button.clicked.connect(lambda: self.go_to_label(self.index + 1))
        self.add_label_button.clicked.connect(self.add_label)
        self.delete_label_button.clicked.connect(self.delete_label)

        self.view.selection_changed.connect(self._show_selection)
        self.view.item_changed.connect(self._item_changed)
        self.view.label_requested.connect(self._label_requested)
        self.view.text_edit_requested.connect(self.properties.edit_words)
        self.properties.edited.connect(self._property_edited)
        self.properties.center_requested.connect(self.center_selected)
        self.properties.fit_requested.connect(self.fit_selected)
        self.properties.delete_requested.connect(self.delete_selected)
        self.properties.spread_requested.connect(self.spread_selected)

        self.printer_choice.currentIndexChanged.connect(self._printer_chosen)
        self.size_choice.currentIndexChanged.connect(self._size_chosen)
        self.density.currentIndexChanged.connect(self._density_chosen)
        self.copies.valueChanged.connect(self._show_print_buttons)
        self.print_button.clicked.connect(self.print_label)
        self.print_all_button.clicked.connect(self.print_all)

        self.recent_strip.open_requested.connect(self.open_recent)
        self.recent_strip.print_requested.connect(self.print_recent)
        self.recent_strip.remove_requested.connect(self._remove_recent)
        self.printer_button.clicked.connect(self.toggle_connection)
        self.settings_button.clicked.connect(self.open_settings)
        self.message_close.clicked.connect(self.message.hide)

        self.service.state_changed.connect(self._show_state)
        self.service.battery_changed.connect(self._show_battery)
        self.service.failed.connect(self.show_message)
        self.service.printed.connect(self._printed)
        # Queued: Qt is still switching its own palette while it sends this
        QGuiApplication.styleHints().colorSchemeChanged.connect(self._refresh_theme, Qt.ConnectionType.QueuedConnection)

    # Appearance

    def set_theme(self, name: str) -> None:
        self.settings.theme = name
        self.settings.save()
        self.apply_settings()

    def apply_settings(self) -> None:
        request_theme(self.settings.theme)
        self.view.margin_mm = self.settings.margin
        self.recent_strip.setVisible(self.settings.show_recent)
        self._refresh_theme()

    def _refresh_theme(self) -> None:
        theme = self.theme = apply_theme(QApplication.instance(), self.settings.theme)
        for button, name in (
            (self.undo_action, "undo"),
            (self.redo_action, "redo"),
            (self.settings_button, "settings"),
            (self.theme_button, self.settings.theme),
            (self.previous_button, "previous"),
            (self.next_button, "next"),
            (self.add_label_button, "plus"),
            (self.delete_label_button, "delete"),
        ):
            button.setIcon(icon(name, theme.text))
        self.message_close.setIcon(icon("close", theme.error_text))
        self.theme_actions[self.settings.theme].setChecked(True)
        self.theme_button.setToolTip(f"Appearance: {dict(THEME_NAMES)[self.settings.theme]}")
        self.theme_button.setAccessibleName(self.theme_button.toolTip())
        self.view.set_theme(theme)
        self.properties.set_theme(theme)
        self._show_recent()
        self._show_state()

    def open_settings(self) -> None:
        dialog = SettingsDialog(self.settings, self)
        dialog.changed.connect(self.apply_settings)
        dialog.test_label_requested.connect(self.print_test_label)
        dialog.exec()

    def show_message(self, text: str) -> None:
        self.message_text.setText(text)
        self.message.show()

    # The document

    @property
    def model(self) -> PrinterModel:
        return MODELS[self.document.printer]

    @property
    def label(self) -> Label:
        return self.document.labels[self.index]

    def _new_document(self) -> Document:
        text = TextItem("New label", font=self.settings.font)
        document = Document(self.settings.printer, tuple(self.settings.size), [Label([text])])
        text.height = min(document.size[1] / 3, 5.0)
        return document

    @property
    def modified(self) -> bool:
        return self.document.to_json() != self._saved_json

    def set_document(self, document: Document, path: Path | None = None) -> None:
        self.document, self.path, self.index = document, path, 0
        self.history.reset(document)
        self._saved_json = document.to_json()
        self._show_document()

    def _show_document(self) -> None:
        self.index = min(self.index, len(self.document.labels) - 1)
        blockers = [QSignalBlocker(box) for box in (self.printer_choice, self.size_choice, self.density)]
        self.printer_choice.setCurrentIndex(self.printer_choice.findData(self.document.printer))
        self.size_choice.clear()
        sizes = list(self.model.sizes)
        if tuple(self.document.size) not in sizes:
            sizes.insert(0, tuple(self.document.size))
        for size in sizes:
            self.size_choice.addItem(size_text(size), size)
        self.size_choice.setCurrentIndex(sizes.index(tuple(self.document.size)))
        self.density.clear()
        for level in range(1, self.model.max_density + 1):
            note = {1: " lightest", self.model.max_density: " darkest"}.get(level, "")
            self.density.addItem(f"{level}{note}", level)
        self.density.setCurrentIndex(min(self.settings.density, self.model.max_density) - 1)
        del blockers
        self.view.show_label(self.document, self.index, self.model)
        self._show_position()
        self._document_changed()

    def _show_position(self) -> None:
        count = len(self.document.labels)
        self.label_position.setText(f"Label {self.index + 1} of {count}")
        self.previous_button.setEnabled(self.index > 0)
        self.next_button.setEnabled(self.index < count - 1)
        self.delete_label_button.setEnabled(count > 1)
        self._show_print_buttons()

    def _document_changed(self) -> None:
        self.undo_action.setEnabled(self.history.can_undo)
        self.redo_action.setEnabled(self.history.can_redo)
        name = self.path.stem if self.path else "New label"
        self.setWindowTitle(f"{name}[*] - NiimPrintX")
        self.setWindowModified(self.modified)
        self._show_warning()

    def _show_warning(self) -> None:
        cut_off = self.view.has_cut_off_items()
        crowded = self.view.crowded_items()
        crossing = any(item.for_cutting for item in crowded)
        self.cut_off_note.setVisible(cut_off or bool(crowded))
        too_wide = "Text crosses a cut line" if crossing else "Words are too close together"
        self.cut_off_note.setText("Part of this won't print" if cut_off else too_wide)
        self.cut_off_note.setToolTip(
            "Make it smaller or move it." if cut_off else "Make the text smaller, or press Fit."
        )

    def _record(self, merge_key: str | None = None) -> None:
        self.history.record(self.document, self.index, merge_key)
        self._document_changed()

    def undo(self) -> None:
        self._restore(self.history.undo())

    def redo(self) -> None:
        self._restore(self.history.redo())

    def _restore(self, state: tuple[Document, int]) -> None:
        self.document, self.index = state
        self._show_document()

    # Labels on the roll

    def go_to_label(self, index: int) -> None:
        if 0 <= index < len(self.document.labels) and index != self.index:
            self.index = index
            self.view.show_label(self.document, index, self.model)
            self._show_position()
            self._document_changed()

    def _label_requested(self, index: int) -> None:
        if index == len(self.document.labels):
            self.add_label()
        else:
            self.go_to_label(index)

    def add_label(self) -> None:
        """Insert a copy of this label after it, since labels on a roll mostly differ in a few words."""
        self.document.labels.insert(self.index + 1, copy.deepcopy(self.label))
        self.index += 1
        self._record()
        self._show_document()

    def delete_label(self) -> None:
        if len(self.document.labels) > 1:
            del self.document.labels[self.index]
            self.index = max(0, self.index - 1)
            self._record()
            self._show_document()

    # Things on the label

    def _show_selection(self) -> None:
        selected = self.view.selected()
        self.properties.show_item(
            selected[0].data_item if len(selected) == 1 else None,
            empty=not self.label.items,
            several=len(selected) > 1,
        )

    def _item_changed(self, finished: bool) -> None:
        self._show_selection()
        self._show_warning()
        if finished:
            self._record("move")

    def _property_edited(self, name: str) -> None:
        for item in self.view.selected():
            if name == "align":
                self._alignment_changed(item)
            item.refresh()
        self._record(name)

    def _alignment_changed(self, item) -> None:
        data = item.data_item
        if item.justified:
            data.spread(self.document.size[0], self.settings.margin)
        elif data.span:  # No longer justified: back to its own width, in the middle
            data.span = 0.0
            middle = self.view.label_rect.center().x() - item.ink().center().x()
            data.x = middle / self.model.dpi * MM_PER_INCH

    def spread_selected(self) -> None:
        """Center each selected thing in an equal part of the label, in their order from left to right."""
        items = [item for item in self.view.selected() if not item.justified]
        items.sort(key=lambda item: item.x() + item.ink().center().x())
        for position, item in enumerate(items):
            middle = self.view.label_rect.width() * (position + 0.5) / len(items)
            item.setX(middle - item.ink().center().x())
        self._record()

    def _place(self, data: TextItem | ImageItem) -> None:
        self.label.items.append(data)
        item = self.view.add_item(data)
        self._center(item)
        self._record()

    def add_text(self) -> None:
        self._place(TextItem("Text", font=self.settings.font, height=min(self.document.size[1] / 3, 5.0)))
        self.properties.edit_words()

    def choose_icon(self) -> None:
        if self._icon_picker is None:
            self._icon_picker = IconPicker(self)
            self._icon_picker.chosen.connect(lambda path: self.add_image(path, shading=False))
        self._icon_picker.open()
        self._icon_picker.search.setFocus()

    def choose_image(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Add image", "", IMAGE_FILTER)
        if path:
            self.add_image(Path(path))

    def add_image(self, path: Path, shading: bool | None = None) -> None:
        try:
            with Image.open(path) as source:
                picture = ImageOps.exif_transpose(source).convert("RGBA")
        except (OSError, ValueError, Image.DecompressionBombError):
            self.show_message(f"{path.name} is not an image this program can read. Try a PNG or JPEG file.")
            return
        picture.thumbnail((MAX_IMAGE_PX, MAX_IMAGE_PX))
        if shading is None:
            shading = _has_grey_tones(picture)
        area = self.view.safe_area()
        per_mm = self.model.dpi / MM_PER_INCH
        scale = min(area.width() / per_mm / picture.width, area.height() / per_mm / picture.height)
        size = (picture.width * scale, picture.height * scale)
        self._place(ImageItem(pil_to_base64(picture), width=size[0], height=size[1], shading=shading))
        self.view.setFocus()

    def _center(self, item) -> None:
        offset = self.view.label_rect.center() - item.ink().center()
        item.setPos(offset)

    def center_selected(self) -> None:
        for item in self.view.selected():
            self._center(item)
        self._record()

    def fit_selected(self) -> None:
        area = self.view.safe_area()
        for item in self.view.selected():
            # Text grows in steps of whole dots, so approach the final size and never exceed it
            for _ in range(3):
                self._scale(item, self._room(item, area))
            while isinstance(item.data_item, TextItem) and self._room(item, area) < 1 and item.data_item.height > 0.8:
                self._scale(item, 0.98)
            item.refresh()
            item.setPos(area.center() - item.ink().center())
        self._show_selection()
        self._record()

    def _room(self, item, area) -> float:
        """How many times larger the item could be."""
        ink = item.ink()
        width = area.width() / max(ink.width(), 1)
        if item.justified:
            placement = place_text(item.data_item, self.model)
            usable = 1.0
            if item.for_cutting:  # Leave a margin inside every piece
                part = placement.width / placement.columns
                usable = 1 - min(2 * area.left() / part, 0.5)
            width = usable / max(placement.fill, 0.01)
        return min(width, area.height() / max(ink.height(), 1))

    @staticmethod
    def _scale(item, factor: float) -> None:
        item.data_item.height *= factor
        if isinstance(item.data_item, ImageItem):
            item.data_item.width *= factor

    def delete_selected(self) -> None:
        selected = self.view.selected()
        if selected:
            doomed = [item.data_item for item in selected]
            self.label.items = [item for item in self.label.items if not any(item is other for other in doomed)]
            self.view.show_label(self.document, self.index, self.model)
            self._record()

    def duplicate_selected(self) -> None:
        for item in self.view.selected():
            data = copy.deepcopy(item.data_item)
            data.x += 1
            data.y += 1
            self.label.items.append(data)
            self.view.add_item(data)
        self._record()

    # Printer, size and print controls

    def _printer_chosen(self) -> None:
        self.document.printer = self.printer_choice.currentData()
        if tuple(self.document.size) not in self.model.sizes:
            self.document.size = _size(self.model.sizes[0])
        self._remember_choice()

    def _size_chosen(self) -> None:
        self.document.size = _size(self.size_choice.currentData())
        self._remember_choice()

    def _remember_choice(self) -> None:
        self.settings.printer = self.document.printer
        if tuple(self.document.size) in self.model.sizes:
            self.settings.size = list(self.document.size)
        self.settings.save()
        self.document.spread_justified_text(self.settings.margin)
        self._record()
        self._show_document()
        self._show_state()

    def _density_chosen(self) -> None:
        self.settings.density = self.density.currentData()
        self.settings.save()

    def _show_print_buttons(self) -> None:
        printing = self.service.state == printer_service.PRINTING
        copies, count = self.copies.value(), len(self.document.labels)
        text = "Print label" if copies == 1 else f"Print {copies} labels"
        self.print_button.setText("Printing…" if printing else text)
        self.print_button.setEnabled(not printing)
        self.print_all_button.setEnabled(not printing)
        self.print_all_button.setVisible(count > 1)
        self.print_all_button.setText(f"Print all {count * copies}")
        self.print_all_button.setToolTip(f"{copies} of each of the {count} labels on the roll")

    # Printing

    def _pages(self, labels: list[Label], size: tuple[float, float]) -> list[Image.Image]:
        offset = self.settings.offset(self.document.printer)
        return [print_image(label, self.model, size, offset) for label in labels]

    def _print(self, labels: list[Label], size: tuple[float, float], copies: int, remember: bool = True) -> None:
        self.message.hide()
        entries = [Document(self.document.printer, size, [copy.deepcopy(label)]) for label in labels]
        self.service.print_pages(
            self.document.printer,
            self._pages(labels, size),
            copies,
            self.density.currentData(),
            entries if remember else [],
        )

    def print_label(self) -> None:
        if self.print_button.isEnabled():
            self._print([self.label], self.document.size, self.copies.value())

    def print_all(self) -> None:
        self._print(self.document.labels, self.document.size, self.copies.value())

    def print_recent(self, entry: Document) -> None:
        if self.print_button.isEnabled():
            self._print(entry.labels, entry.size, 1)

    def print_test_label(self, printer: str) -> None:
        model, size = MODELS[printer], tuple(self.settings.size)
        page = print_image(alignment_label(size), model, size, self.settings.offset(printer))
        self.service.print_pages(printer, [page], 1, self.settings.density, [])

    def _printed(self, entries: list[Document]) -> None:
        for entry in reversed(entries):
            self.recent.add(entry)
        if entries:
            self._show_recent()

    def _show_recent(self) -> None:
        self.recent_strip.show_entries(self.recent.entries, self.theme)

    def _remove_recent(self, entry: Document) -> None:
        self.recent.remove(entry)
        self._show_recent()

    def open_recent(self, entry: Document) -> None:
        if self._may_discard():
            self.set_document(copy.deepcopy(entry))

    # Connection

    def toggle_connection(self) -> None:
        self.message.hide()
        if self.service.state == printer_service.DISCONNECTED:
            self.service.connect_to(self.document.printer)
        elif self.service.state == printer_service.CONNECTED:
            self.service.disconnect_printer()

    def connect_last_printer(self) -> None:
        if self.settings.auto_connect and self.settings.last_connected in MODELS:
            self.service.connect_to(self.settings.last_connected)

    def _show_battery(self, percentage: int | None) -> None:
        self._battery = percentage
        self._show_state()

    def _show_state(self) -> None:
        state = self.service.state
        connected = state in (printer_service.CONNECTED, printer_service.PRINTING)
        name = MODELS.get(self.service.model, self.model).name.replace("_", "-")
        if connected:
            text = f"{name} connected" if state == printer_service.CONNECTED else f"{name} printing"
            if self._battery is not None:
                text += f", {self._battery}%"
            if self.settings.last_connected != self.service.model:
                self.settings.last_connected = self.service.model
                self.settings.save()
        elif state == printer_service.CONNECTING:
            text = f"Looking for {name}…"
        else:
            text = f"Connect {self.model.name.replace('_', '-')}"
        self.printer_button.setText(("● " if connected else "○ ") + text)
        self.printer_button.setToolTip("Disconnect" if connected else "Connect to the printer over Bluetooth")
        self.printer_button.setEnabled(state in (printer_service.DISCONNECTED, printer_service.CONNECTED))
        self._show_print_buttons()

    # Files

    def new_file(self) -> None:
        if self._may_discard():
            self.set_document(self._new_document())

    def open_file(self) -> None:
        if self._may_discard():
            path, _ = QFileDialog.getOpenFileName(self, "Open label", "", FILE_FILTER)
            if path:
                self.load(Path(path))

    def load(self, path: Path) -> None:
        try:
            document = Document.load(path)
        except DocumentError as e:
            self.show_message(f"Could not open {path.name}. {e}")
        except OSError as e:
            self.show_message(f"Could not open {path.name}. {e.strerror}.")
        else:
            self.message.hide()
            self.set_document(document, path)

    def save_file(self) -> bool:
        return self._write(self.path) if self.path else self.save_file_as()

    def save_file_as(self) -> bool:
        suggestion = str(self.path) if self.path else f"{_file_name(self.label.title)}.niim"
        path, _ = QFileDialog.getSaveFileName(self, "Save label", suggestion, FILE_FILTER)
        return self._write(Path(path)) if path else False

    def _write(self, path: Path) -> bool:
        try:
            self.document.save(path)
        except OSError as e:
            self.show_message(f"Could not save {path.name}. {e.strerror}.")
            return False
        self.path = path
        self._saved_json = self.document.to_json()
        self._document_changed()
        return True

    def export_picture(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Save label as picture", f"{_file_name(self.label.title)}.png", "PNG image (*.png)"
        )
        if path and not render_label(self.label, self.model, self.document.size).save(path):
            self.show_message(f"Could not save {Path(path).name}. Check that you can write to that folder.")

    def _may_discard(self) -> bool:
        if not self.modified:
            return True
        buttons = QMessageBox.StandardButton
        answer = QMessageBox.question(
            self,
            "Save changes?",
            "This label has changes that are not saved.",
            buttons.Save | buttons.Discard | buttons.Cancel,
            buttons.Save,
        )
        return self.save_file() if answer == buttons.Save else answer == buttons.Discard

    # Between runs

    def restore_session(self) -> None:
        """Bring back the last label, including changes that were never saved."""
        if not self.settings.reopen_last:
            return
        try:
            document = Document.load(data_folder() / "session.niim")
        except (OSError, DocumentError):
            return
        stored = (data_folder() / "session-path.txt").read_text(encoding="utf-8") if self._has_session_path() else ""
        self.set_document(document, Path(stored) if stored and Path(stored).exists() else None)
        if self.path:
            try:
                self._saved_json = Document.load(self.path).to_json()
            except (OSError, DocumentError):
                self.path = None
        self._document_changed()

    @staticmethod
    def _has_session_path() -> bool:
        return (data_folder() / "session-path.txt").exists()

    def _save_session(self) -> None:
        self.document.save(data_folder() / "session.niim")
        (data_folder() / "session-path.txt").write_text(str(self.path or ""), encoding="utf-8")

    def closeEvent(self, event) -> None:
        if self.service.state == printer_service.PRINTING and not self._may_stop_printing():
            event.ignore()
            return
        # With the session kept, nothing is lost and there is no reason to ask
        if not self.settings.reopen_last and not self._may_discard():
            event.ignore()
            return
        if self.settings.reopen_last:
            try:
                self._save_session()
            except OSError:
                if not self._may_discard():
                    event.ignore()
                    return
        self.settings.geometry = bytes(self.saveGeometry().toBase64()).decode("ascii")
        self.settings.save()
        self.hide()  # Disconnecting can take a moment
        self.service.close()
        event.accept()

    def _may_stop_printing(self) -> bool:
        buttons = QMessageBox.StandardButton
        question = "The printer is still working. Quit and stop printing?"
        answer = QMessageBox.question(self, "Stop printing?", question, buttons.Yes | buttons.No, buttons.No)
        return answer == buttons.Yes

    # Dropping files on the window

    def dragEnterEvent(self, event) -> None:
        if any(url.isLocalFile() for url in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        paths = [Path(url.toLocalFile()) for url in event.mimeData().urls() if url.isLocalFile()]
        event.acceptProposedAction()
        # Handle it after the drop is finished, since this can open a dialog
        QTimer.singleShot(0, lambda: self._open_dropped(paths))

    def _open_dropped(self, paths: list[Path]) -> None:
        for path in paths:
            if path.suffix.lower() == ".niim":
                if self._may_discard():
                    self.load(path)
                return
            self.add_image(path)


def _size(size) -> tuple[float, float]:
    return float(size[0]), float(size[1])


def _has_grey_tones(picture: Image.Image) -> bool:
    """Tell photos from drawings: more than a tenth of the picture is neither light nor dark."""
    background = Image.new("RGBA", picture.size, "white")
    histogram = Image.alpha_composite(background, picture).convert("L").histogram()
    return sum(histogram[50:206]) > sum(histogram) * 0.1


def _file_name(title: str) -> str:
    return "".join(character for character in title if character.isalnum() or character in " ._-").strip() or "label"
