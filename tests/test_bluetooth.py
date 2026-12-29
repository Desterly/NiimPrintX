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
