import asyncio
import time
from types import SimpleNamespace

import pytest
from PIL import Image
from PySide6.QtCore import QCoreApplication, QSettings

from NiimPrintX.nimmy.exception import DeviceNotFound
from NiimPrintX.ui import printer_service
from NiimPrintX.ui.document import Document, Label, TextItem
from NiimPrintX.ui.history import History, RecentLabels
from NiimPrintX.ui.settings import Settings

from .test_print_job import FakePrinter

pytestmark = pytest.mark.usefixtures("qapp")


@pytest.fixture(autouse=True)
def private_settings(tmp_path):
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path / "config"))


def test_settings_survive_a_restart():
    settings = Settings.load()
    assert settings == Settings()
    settings.theme, settings.size, settings.offsets = "dark", [50, 14], {"d11": [-1.0, 0.5]}
    settings.save()
    assert Settings.load() == settings
    assert Settings.load().offset("d11") == (-1.0, 0.5)
    assert Settings.load().offset("d110") == (0, 0)


def test_damaged_settings_fall_back_to_defaults(tmp_path):
    settings = Settings(theme="pink", printer="x", size=[1, 1], margin=900, offsets={"d11": "a"})
    settings.save()
    loaded = Settings.load()
    assert (loaded.theme, loaded.printer, loaded.size, loaded.margin) == ("system", "d11", [40, 12], 5.0)
    assert loaded.offset("d11") == (0, 0)


def test_history_undo_redo_and_merging():
    document = Document()
    history = History(document)
    item = TextItem("a")
    document.labels[0].items.append(item)
    history.record(document, 0)
    for text in ("ab", "abc"):
        item.text = text
        history.record(document, 0, "typing")
    assert history.undo()[0].labels[0].items[0].text == "a"
    assert history.undo()[0].labels[0].items == []
    assert not history.can_undo
    assert history.redo()[0].labels[0].items[0].text == "a"
    assert history.redo()[0].labels[0].items[0].text == "abc"
    assert not history.can_redo


def test_recent_labels_are_unique_and_persistent(tmp_path):
    recent = RecentLabels(tmp_path / "recent.json")
    first, second = (Document(labels=[Label([TextItem(text)])]) for text in "ab")
    for entry in (first, second, first):
        recent.add(entry)
    assert RecentLabels(recent.path).entries == [first, second]
    recent.path.write_text("[{}]")
    assert RecentLabels(recent.path).entries == []


@pytest.fixture
def service(fake_bleak, monkeypatch, device):
    fake = FakePrinter()

    async def find_device(model):
        if model != "d11":
            raise DeviceNotFound(model)
        return device

    original = fake_bleak.connect

    async def connect(self):
        self.responder = fake
        await original(self)

    monkeypatch.setattr(fake_bleak, "connect", connect)
    monkeypatch.setattr(printer_service, "find_device", find_device)
    service = printer_service.PrinterService()
    log = []
    service.state_changed.connect(lambda state: log.append(state))
    service.failed.connect(lambda message: log.append(message))
    service.printed.connect(lambda tag: log.append(("printed", tag)))
    yield SimpleNamespace(service=service, fake=fake, log=log, clients=fake_bleak.instances)
    service.close()


def wait_for(condition):
    deadline = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        QCoreApplication.processEvents()
        time.sleep(0.005)


def test_print_connects_first(service):
    pages = [Image.new("L", (96, 4), 255), Image.new("L", (96, 4), 255)]
    service.service.print_pages("d11", pages, 1, 5, "tag")
    wait_for(lambda: ("printed", "tag") in service.log)
    assert service.log == ["connecting", "connected", "printing", "connected", ("printed", "tag")]
    # The D11 has three density levels
    assert [packet.data for packet in service.fake.received if packet.type == 0x21] == [b"\x03", b"\x03"]


def test_missing_printer_gives_advice(service):
    service.service.connect_to("d110")
    wait_for(lambda: len(service.log) == 3)
    assert service.log[:2] == ["connecting", "disconnected"]
    assert "No D110 found" in service.log[2]


def test_failed_print_keeps_the_connection(service):
    service.service.connect_to("d11")
    wait_for(lambda: "connected" in service.log)
    from NiimPrintX.nimmy.packet import NiimbotPacket

    service.fake.overrides[0x01] = NiimbotPacket(0xDB, b"\x01")
    service.service.print_pages("d11", [Image.new("L", (96, 4), 255)], 1, 3)
    wait_for(lambda: any("cover is open" in str(entry) for entry in service.log))
    assert service.service.state == "connected"


def test_lost_printer_is_noticed(service, monkeypatch):
    monkeypatch.setattr(service.service, "HEARTBEAT_SECONDS", 0.01)
    service.service.connect_to("d11")
    wait_for(lambda: "connected" in service.log)

    service.clients[0].is_connected = False
    wait_for(lambda: service.log[-1] == "disconnected")


def test_close_releases_the_printer(service):
    service.service.connect_to("d11")
    wait_for(lambda: "connected" in service.log)
    service.service.close()
    assert not service.clients[0].is_connected


def closing_time(service):
    start = time.monotonic()
    service.service.close()
    return time.monotonic() - start


def test_close_does_not_wait_for_a_scan(service, monkeypatch):
    async def endless_scan(model):
        await asyncio.sleep(60)

    monkeypatch.setattr(printer_service, "find_device", endless_scan)
    service.service.connect_to("d11")
    service.service.connect_to("d11")  # Waits behind the first one
    wait_for(lambda: "connecting" in service.log)
    assert closing_time(service) < 1


def test_close_disconnects_while_the_printer_does_not_answer(service, monkeypatch):
    service.service.connect_to("d11")
    wait_for(lambda: "connected" in service.log)
    client = service.clients[0]
    client.responder = lambda data: []
    before = len(client.written)
    service.service.print_pages("d11", [Image.new("L", (96, 4), 255)], 1, 3)
    wait_for(lambda: len(client.written) > before)
    assert closing_time(service) < 1
    assert not client.is_connected


def test_close_during_connecting_releases_the_link(service, fake_bleak, monkeypatch):
    async def slow_subscribe(self, char, handler):
        await asyncio.sleep(60)

    monkeypatch.setattr(fake_bleak, "start_notify", slow_subscribe)
    service.service.connect_to("d11")
    wait_for(lambda: service.clients and service.clients[0].is_connected)
    assert closing_time(service) < 1
    assert not service.clients[0].is_connected
