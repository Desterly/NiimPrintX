import pytest

from NiimPrintX.nimmy.exception import PrinterException
from NiimPrintX.nimmy.printer import PrinterClient

from .conftest import CHAR_UUID


async def test_connect_succeeds_and_finds_characteristic(fake_bleak, device):
    printer = PrinterClient(device)
    assert await printer.connect() is True
    assert printer.char_uuid == CHAR_UUID
    # The BLEDevice itself is passed so bleak does not have to scan again.
    assert fake_bleak.instances[0].target is device
    await printer.disconnect()


async def test_connect_disconnects_when_characteristic_is_missing(fake_bleak, device, monkeypatch):
    async def connect(self):
        self.is_connected = True
        self.services = []

    monkeypatch.setattr(fake_bleak, "connect", connect)
    with pytest.raises(PrinterException, match="characteristics"):
        await PrinterClient(device).connect()
    assert not fake_bleak.instances[0].is_connected


async def test_context_manager_disconnects(fake_bleak, device):
    async with PrinterClient(device) as printer:
        assert printer.transport.is_connected
    assert not printer.transport.is_connected


def test_unconnected_client_can_be_discarded(device, recwarn):
    printer = PrinterClient(device)
    assert not hasattr(printer, "__del__")
