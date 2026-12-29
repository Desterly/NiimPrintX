from types import SimpleNamespace

import pytest

from NiimPrintX.nimmy import bluetooth
from NiimPrintX.nimmy.exception import BLEException


@pytest.fixture
def advertise(monkeypatch):
    """Make BleakScanner report the given (name, service_uuids) pairs."""

    def _advertise(*entries):
        found = {}
        for index, (name, uuids) in enumerate(entries):
            device = SimpleNamespace(name=name, address=str(index))
            found[str(index)] = (device, SimpleNamespace(local_name=name, service_uuids=uuids, rssi=-50))

        async def discover(*, return_adv=False):
            return found if return_adv else [device for device, _ in found.values()]

        monkeypatch.setattr(bluetooth.BleakScanner, "discover", discover)

    return _advertise


async def test_prefers_identity_without_services(advertise):
    advertise(("D110-X", ["some-uuid"]), ("D110-X", []))
    assert (await bluetooth.find_device("d110")).address == "1"


async def test_falls_back_to_identity_with_services(advertise):
    advertise((None, []), ("B1-X", ["some-uuid"]))
    assert (await bluetooth.find_device("b1")).address == "1"


async def test_no_match_raises(advertise):
    advertise((None, []), ("Headphones", []))
    with pytest.raises(BLEException, match="d110"):
        await bluetooth.find_device("d110")


async def test_exact_model_wins_over_longer_model_name(advertise):
    advertise(("D110-X", []), ("D11-X", []))
    assert (await bluetooth.find_device("d11")).address == "1"


async def test_transport_connects_when_bleak_returns_none(fake_bleak):
    async with bluetooth.BLETransport("AA:BB") as transport:
        assert transport.is_connected
    assert not transport.is_connected


async def test_transport_connect_is_idempotent(fake_bleak):
    transport = bluetooth.BLETransport()
    await transport.connect("AA:BB")
    await transport.connect("AA:BB")
    assert len(fake_bleak.instances) == 1


async def test_transport_switches_device(fake_bleak):
    transport = bluetooth.BLETransport()
    await transport.connect("AA:BB")
    await transport.connect("CC:DD")
    assert [client.target for client in fake_bleak.instances] == ["AA:BB", "CC:DD"]
    assert not fake_bleak.instances[0].is_connected


@pytest.mark.parametrize("error", [bluetooth.BleakError("gone"), TimeoutError()])
async def test_transport_wraps_connect_errors(fake_bleak, monkeypatch, error):
    async def fail(self):
        raise error

    monkeypatch.setattr(fake_bleak, "connect", fail)
    with pytest.raises(BLEException, match="Failed to connect"):
        await bluetooth.BLETransport().connect("AA:BB")


async def test_transport_wraps_write_errors(fake_bleak, monkeypatch):
    async def fail(self, char, data):
        raise bluetooth.BleakError("link lost")

    monkeypatch.setattr(fake_bleak, "write_gatt_char", fail)
    async with bluetooth.BLETransport("AA:BB") as transport:
        with pytest.raises(BLEException, match="link lost"):
            await transport.write(b"x", "uuid")


async def test_transport_write_requires_connection():
    with pytest.raises(BLEException, match="not connected"):
        await bluetooth.BLETransport().write(b"x", "uuid")


async def test_scan_failure_is_reported(monkeypatch):
    async def discover(**kwargs):
        raise bluetooth.BleakError("no adapter")

    monkeypatch.setattr(bluetooth.BleakScanner, "discover", discover)
    with pytest.raises(BLEException, match="no adapter"):
        await bluetooth.find_device("d110")
