"""Shared fakes that stand in for bleak so tests need no Bluetooth hardware."""

from types import SimpleNamespace

import pytest

from NiimPrintX.nimmy import bluetooth

CHAR_UUID = "bef8d6c9-9c21-4c9e-b632-bd58c1009f9f"


class FakeBleakClient:
    """Mimics bleak >= 1.0, where connect() and disconnect() return None."""

    instances: list["FakeBleakClient"] = []

    def __init__(self, target, **kwargs):
        self.target = target
        self.is_connected = False
        self.handler = None
        self.written = []
        self.notify_starts = 0
        self.disconnects = 0
        # Called with each written packet; returns the raw notifications to send back.
        self.responder = lambda data: []
        self.services = [
            SimpleNamespace(
                uuid="e7810a71-73ae-499d-8c15-faa9aef0c3f2",
                characteristics=[
                    SimpleNamespace(
                        uuid=CHAR_UUID,
                        handle=1,
                        properties=["read", "write-without-response", "notify"],
                    )
                ],
            )
        ]
        FakeBleakClient.instances.append(self)

    async def connect(self):
        self.is_connected = True

    async def disconnect(self):
        self.is_connected = False
        self.disconnects += 1

    async def start_notify(self, char, handler):
        self.notify_starts += 1
        self.handler = handler

    async def stop_notify(self, char):
        self.handler = None

    async def write_gatt_char(self, char, data):
        self.written.append(bytes(data))
        for reply in self.responder(bytes(data)):
            self.handler(char, bytearray(reply))


@pytest.fixture
def fake_bleak(monkeypatch):
    FakeBleakClient.instances = []
    monkeypatch.setattr(bluetooth, "BleakClient", FakeBleakClient)
    return FakeBleakClient


@pytest.fixture
def device():
    return SimpleNamespace(name="D110-TEST", address="AA:BB:CC:DD:EE:FF")


@pytest.fixture(scope="session")
def qapp():
    """The one QApplication, without needing a screen."""
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    yield QApplication.instance() or QApplication(["niimprintx-tests"])
