import asyncio
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress

from bleak import BleakClient, BleakScanner
from bleak.backends.characteristic import BleakGATTCharacteristic
from bleak.backends.device import BLEDevice
from bleak.exc import BleakError

from .exception import BLEException, DeviceNotFound
from .logger_config import get_logger

logger = get_logger()


async def find_device(device_name_prefix: str) -> BLEDevice:
    """Return the advertising printer that best matches the model name.

    Some models (the D110 for example) advertise as two devices with the same name: one lists
    services and one does not. Only the one without services accepts print commands, so it is
    preferred; a device with services is still used when it is the only match.
    """
    prefix = device_name_prefix.lower()
    try:
        discovered = await BleakScanner.discover(return_adv=True)
    except (BleakError, OSError) as e:
        raise BLEException(f"Bluetooth scan failed, is Bluetooth turned on? ({e or type(e).__name__})") from e

    candidates = []
    for device, advertisement in discovered.values():
        name = (device.name or advertisement.local_name or "").lower()
        if name.startswith(prefix):
            # "d11" is also a prefix of "D110-..." and "D11_H-...", so rank exact model names first.
            other_model = name.partition("-")[0] != prefix
            rank = (other_model, len(advertisement.service_uuids) > 0)
            candidates.append((rank, device))

    if not candidates:
        raise DeviceNotFound(f"Failed to find device {device_name_prefix}")
    return min(candidates, key=lambda candidate: candidate[0])[1]


async def scan_devices(device_name: str | None = None) -> BLEDevice | None:
    print("Scanning for devices...")
    devices = await BleakScanner.discover()
    for device in devices:
        if device_name:
            if device.name and device_name.lower() in device.name.lower():
                print(f"Found device: {device.name} at {device.address}")
                return device
        else:
            print(f"Found device: {device.name} at {device.address}")
    return None


class BLETransport:
    """Thin wrapper around BleakClient.

    ``device`` may be an address or, preferably, the BLEDevice found while scanning: with only an
    address bleak has to scan again before it can connect.
    """

    def __init__(self, device: BLEDevice | str | None = None):
        self.device = device
        self.client: BleakClient | None = None

    async def __aenter__(self):
        # Automatically connect if a device is provided during initialization
        if self.device:
            await self.connect(self.device)
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.disconnect()

    @property
    def is_connected(self) -> bool:
        return self.client is not None and self.client.is_connected

    async def connect(self, device: BLEDevice | str) -> None:
        """Connect to the device, raising BLEException when that is not possible."""
        if self.is_connected:
            if device == self.device:
                return
            await self.disconnect()

        self.device = device
        self.client = BleakClient(device)
        try:
            # Since bleak 1.0 connect() returns None and reports failure only by raising.
            await self.client.connect()
        except (BleakError, OSError) as e:  # OSError includes TimeoutError
            raise BLEException(f"Failed to connect to {device}: {e or type(e).__name__}") from e
        except asyncio.CancelledError:
            with suppress(Exception):
                await self.client.disconnect()
            raise
        logger.info(f"Connected to {device}")

    async def disconnect(self) -> None:
        if self.is_connected:
            await self.client.disconnect()
            logger.info("Disconnected.")

    async def write(self, data: bytes, char_uuid: str) -> None:
        with self._connected_client() as client:
            await client.write_gatt_char(char_uuid, data)

    async def start_notification(
        self, char_uuid: str, handler: Callable[[BleakGATTCharacteristic, bytearray], None]
    ) -> None:
        with self._connected_client() as client:
            await client.start_notify(char_uuid, handler)

    async def stop_notification(self, char_uuid: str) -> None:
        with self._connected_client() as client:
            await client.stop_notify(char_uuid)

    @contextmanager
    def _connected_client(self) -> Iterator[BleakClient]:
        """Yield the client, turning bleak errors into BLEException."""
        if not self.is_connected:
            raise BLEException("BLE client is not connected.")
        try:
            yield self.client
        except (BleakError, OSError) as e:
            raise BLEException(f"Bluetooth operation failed: {e or type(e).__name__}") from e
