from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image
from PySide6.QtCore import QObject, QPoint, QSettings, Qt, Signal
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog, QMessageBox

from NiimPrintX.ui import main_window
from NiimPrintX.ui.document import Document, ImageItem, Label, TextItem
from NiimPrintX.ui.icon_picker import ICON_FOLDER, IconPicker
from NiimPrintX.ui.main_window import MainWindow
from NiimPrintX.ui.settings import Settings
from NiimPrintX.ui.settings_dialog import SettingsDialog


class FakeService(QObject):
    state_changed = Signal(str)
    battery_changed = Signal(object)
    failed = Signal(str)
    printed = Signal(object)

    def __init__(self):
        super().__init__()
        self.state, self.model = "disconnected", ""
        self.calls = []

    def connect_to(self, model):
        self.calls.append(("connect", model))

    def disconnect_printer(self):
        self.calls.append(("disconnect",))

    def print_pages(self, model, pages, copies, density, tag):
        self.calls.append(SimpleNamespace(model=model, pages=pages, copies=copies, density=density, tag=tag))

    def close(self):
        self.calls.append(("close",))


@pytest.fixture
def folders(qapp, tmp_path, monkeypatch):
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path / "config"))
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(main_window, "data_folder", lambda: data)
    return data


@pytest.fixture
def window(folders):
    window = MainWindow(Settings.load(), FakeService())
    window.show()
    yield window
    window.hide()
    window.deleteLater()


def select(window, position=0):
    window.view.scene().clearSelection()
    data = window.label.items[position]
    item = next(item for item in window.view.items_on_label() if item.data_item is data)
    item.setSelected(True)
    return item


def test_typing_changes_the_label_and_can_be_undone(window):
    select(window)
    window.properties.words.setPlainText("Hello")
    assert window.label.items[0].text == "Hello"
    assert window.isWindowModified()
    window.undo()
    assert window.label.items[0].text == "New label"
    assert not window.isWindowModified()
    window.redo()
    assert window.label.items[0].text == "Hello"


def test_selecting_does_not_count_as_a_change(window):
    window.add_text()
    before = window.document.to_json()
    select(window, 0)
    select(window, 1)
    assert window.document.to_json() == before


def test_every_text_property_is_applied(window):
    select(window)
    panel = window.properties
    panel.bold.click()
    panel.align_buttons["center"].click()
    panel.height_box.setValue(3.2)
    panel.spacing.setValue(0.4)
    item = window.label.items[0]
    assert (item.bold, item.align, item.height, item.spacing) == (True, "center", 3.2, 0.4)


def test_drag_moves_and_handle_resizes(window, qapp):
    item = select(window)
    view = window.view
    x, height = item.data_item.x, item.data_item.height
    start = view.mapFromScene(item.mapToScene(item.box().center()))
    QTest.mousePress(view.viewport(), Qt.MouseButton.LeftButton, pos=start)
    QTest.mouseMove(view.viewport(), start + QPoint(40, 0))
    QTest.mouseRelease(view.viewport(), Qt.MouseButton.LeftButton, pos=start + QPoint(40, 0))
    # QTest moves do not carry the pressed button on every platform, so fall back to the keyboard
    if item.data_item.x == x:
        view.setFocus()
        QTest.keyClick(view, Qt.Key.Key_Right)
    assert item.data_item.x > x
    item._resize_from = (item.box().width(), item.box().height(), height, 0)
    corner = item.box().bottomRight() * 2
    item.mouseMoveEvent(SimpleNamespace(pos=lambda: corner))
    assert item.data_item.height == pytest.approx(height * 2, rel=0.01)


def test_center_and_fit(window):
    item = select(window)
    window.fit_selected()
    area, ink = window.view.safe_area(), item.ink().translated(item.pos())
    assert ink.width() <= area.width() + 1 and ink.height() <= area.height() + 1
    assert max(ink.width() / area.width(), ink.height() / area.height()) > 0.9
    assert abs(ink.center().x() - area.center().x()) <= 1
    assert not window.cut_off_note.isVisible()


def test_warns_when_something_is_cut_off(window):
    select(window)
    window.properties.words.setPlainText("A very long line that cannot possibly fit on this label")
    assert window.cut_off_note.isVisible()


def test_delete_and_duplicate(window):
    select(window)
    window.duplicate_selected()
    assert len(window.label.items) == 2
    window.delete_selected()
    assert len(window.label.items) == 1


def test_labels_on_the_roll(window):
    window.add_label()
    select(window)
    window.properties.words.setPlainText("Second")
    assert [label.title for label in window.document.labels] == ["New label", "Second"]
    window.go_to_label(0)
    assert window.label_position.text() == "Label 1 of 2"
    window.view.label_requested.emit(1)
    assert window.index == 1
    window.delete_label()
    assert [label.title for label in window.document.labels] == ["New label"]


def test_print_uses_the_visible_controls(window):
    window.settings.offsets["d11"] = [-1.0, 0.0]
    window.copies.setValue(3)
    window.density.setCurrentIndex(1)
    assert window.print_button.text() == "Print 3 labels"
    window.print_button.click()
    job = window.service.calls[-1]
    assert (job.model, job.copies, job.density) == ("d11", 3, 2)
    assert [page.size for page in job.pages] == [(96, 320)]


def test_printed_labels_can_be_printed_again(window):
    window.print_label()
    window.service.printed.emit(window.service.calls[-1].tag)
    select(window)
    window.properties.words.setPlainText("Changed")
    entry = window.recent.entries[0]
    assert entry.labels[0].title == "New label"
    window.print_recent(entry)
    assert window.service.calls[-1].pages[0].tobytes() == window.service.calls[0].pages[0].tobytes()


def test_print_all_prints_every_label(window):
    window.add_label()
    window.copies.setValue(2)
    assert window.print_all_button.text() == "Print all 4"
    window.print_all_button.click()
    assert len(window.service.calls[-1].pages) == 2


def test_printer_and_size_are_remembered(window):
    window.printer_choice.setCurrentIndex(window.printer_choice.findText("D110"))
    window.size_choice.setCurrentIndex(window.size_choice.findText("50 × 14 mm"))
    settings = Settings.load()
    assert (settings.printer, settings.size) == ("d110", [50, 14])
    assert (window.document.printer, window.document.size) == ("d110", (50, 14))


def test_theme_choice_is_applied_and_remembered(window, qapp):
    for name, dark in (("dark", True), ("light", False)):
        window.theme_actions[name].trigger()
        assert Settings.load().theme == name
        assert window.theme.dark is dark
        assert (qapp.palette().window().color().lightness() < 128) is dark
    window.theme_actions["system"].trigger()
    assert Settings.load().theme == "system"


def test_session_comes_back_with_unsaved_changes(window):
    select(window)
    window.properties.words.setPlainText("Unsaved")
    window.close()
    assert window.service.calls[-1] == ("close",)
    again = MainWindow(Settings.load(), FakeService())
    again.restore_session()
    assert again.label.title == "Unsaved"


def test_closing_asks_when_the_session_is_not_kept(window, monkeypatch):
    window.settings.reopen_last = False
    window.add_text()
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Cancel)
    assert not window.close()
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Discard)
    assert window.close()


def test_save_and_open(window, tmp_path, monkeypatch):
    path = tmp_path / "mine.niim"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(path), ""))
    window.add_text()
    assert window.save_file()
    assert not window.isWindowModified() and "mine" in window.windowTitle()
    expected = window.document
    window.new_file()
    window.load(path)
    assert window.document == expected
    path.write_text("broken")
    window.load(path)
    assert "Could not open mine.niim" in window.message_text.text()
    assert window.document == expected


def test_add_images(window, tmp_path):
    photo = tmp_path / "photo.png"
    Image.linear_gradient("L").save(photo)
    window.add_image(photo)
    item = window.label.items[-1]
    assert isinstance(item, ImageItem) and item.shading
    assert item.height == pytest.approx(9, abs=0.2)  # 12 mm less a margin on both sides
    window.add_image(Path(__file__))
    assert "not an image" in window.message_text.text()


def test_icon_picker_finds_and_adds_icons(window, qapp):
    picker = IconPicker(window)
    picker.chosen.connect(lambda path: window.add_image(path, shading=False))
    picker.show()
    picker.search.setText("home")
    visible = [picker.icons.item(row) for row in range(picker.icons.count()) if not picker.icons.item(row).isHidden()]
    assert visible
    picker._choose(visible[0])
    assert isinstance(window.label.items[-1], ImageItem)
    picker.show()
    picker.search.setText("zzz")
    assert picker.empty.isVisible()


def test_every_icon_has_an_original():
    for preview in ICON_FOLDER.glob("*/50x50/*.png"):
        assert (preview.parent.parent / "original" / preview.name).exists(), preview


def test_settings_dialog_saves_at_once(window):
    dialog = SettingsDialog(window.settings, window)
    dialog.along.setValue(-1.0)
    dialog.margin.setValue(2.0)
    dialog.printer.setCurrentIndex(dialog.printer.findText("D110"))
    assert dialog.along.value() == 0
    settings = Settings.load()
    assert (settings.offset("d11"), settings.offset("d110")) == ((-1.0, 0.0), (0.0, 0.0))
    assert (settings.margin, settings.printer) == (2.0, "d110")


def test_connection_button(window):
    window.printer_button.click()
    assert window.service.calls == [("connect", "d11")]
    window.service.state, window.service.model = "connected", "d11"
    window.service.state_changed.emit("connected")
    window.service.battery_changed.emit(75)
    assert "D11 connected, 75%" in window.printer_button.text()
    assert Settings.load().last_connected == "d11"
    window.printer_button.click()
    assert window.service.calls[-1] == ("disconnect",)


def test_start_connects_to_the_last_printer(window):
    window.connect_last_printer()
    assert window.service.calls == []
    window.settings.last_connected = "d11"
    window.connect_last_printer()
    assert window.service.calls == [("connect", "d11")]


def test_label_on_wide_paper_shows_what_cannot_print(window):
    window.set_document(Document("d11", (30, 14), [Label([TextItem("X", x=2, y=-3)])]))
    assert window.view.safe_area().height() <= 96
    assert window.cut_off_note.isVisible()


def test_justify_for_cutting(window):
    item = select(window)
    window.properties.words.setPlainText("#21 #22 #23")
    window.properties.align_buttons["justify"].click()
    data = item.data_item
    assert (data.align, data.x, data.span) == ("justify", 0, 40)
    item.setPos(50, 20)
    assert (item.x(), item.y()) == (0, 20)

    window.fit_selected()
    placement = main_window.place_text(data, window.model)
    assert placement.columns == 3 and placement.fill < 1
    assert not window.cut_off_note.isVisible()
    window.properties.height_box.setValue(9)
    assert window.view.crowded_items()[0].for_cutting and window.cut_off_note.isVisible()

    window.size_choice.setCurrentIndex(window.size_choice.findText("50 × 14 mm"))
    assert window.label.items[0].span == 50

    item = select(window)
    window.properties.align_buttons["left"].click()
    assert item.data_item.span == 0
    assert item.ink().center().x() + item.x() == pytest.approx(window.view.label_rect.center().x(), abs=1)


def test_words_accept_tabs(window):
    select(window)
    window.properties.edit_words()
    QTest.keyClicks(window.properties.words, "a")
    QTest.keyClick(window.properties.words, Qt.Key.Key_Tab)
    QTest.keyClicks(window.properties.words, "b")
    assert window.label.items[0].text == "a\tb"
    assert window.label.title == "a b"


def test_spread_several_items(window):
    window.label.items.clear()
    for text, x in (("#23", 30), ("#21", 1), ("#22", 9)):
        window.label.items.append(TextItem(text, x=x, y=3, height=3))
    window.view.show_label(window.document, 0, window.model)
    for item in window.view.items_on_label():
        item.setSelected(True)
    assert window.properties.spread_button.isVisible()
    window.properties.spread_button.click()
    middles = {i.data_item.text: i.x() + i.ink().center().x() for i in window.view.items_on_label()}
    assert [middles[text] for text in ("#21", "#22", "#23")] == pytest.approx([320 / 6, 160, 320 * 5 / 6], abs=1)


def test_justify_edge_to_edge(window):
    item = select(window)
    window.properties.words.setPlainText("#21 #22 #23")
    window.properties.align_buttons["edges"].click()
    assert (item.data_item.x, item.data_item.span) == pytest.approx((1.5, 37), abs=0.07)
    window.fit_selected()
    area, ink = window.view.safe_area(), item.ink().translated(item.pos())
    assert ink.left() == pytest.approx(area.left(), abs=3)
    assert ink.right() == pytest.approx(area.right(), abs=3)
    assert not item.for_cutting and not window.cut_off_note.isVisible()

    left = item.x()
    item.setPos(80, 10)
    assert item.x() == left
    window.properties.height_box.setValue(7)
    assert window.cut_off_note.isVisible()

    window.properties.align_buttons["justify"].click()
    assert (item.data_item.x, item.data_item.span) == (0, 40)


def test_closing_while_printing_asks_first(window, monkeypatch):
    window.service.state = "printing"
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.No)
    assert not window.close()
    assert ("close",) not in window.service.calls
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Yes)
    assert window.close()
    assert window.service.calls[-1] == ("close",)
