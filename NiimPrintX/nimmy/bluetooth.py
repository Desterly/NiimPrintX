import asyncio
from bleak import BleakClient, BleakScanner

from .exception import BLEException
from .logger_config import get_logger

logger = get_logger()


async def find_device(device_name_prefix):
    """Return the advertising printer that best matches the model name.

    Some models (the D110 for example) advertise as two devices with the same name: one lists
    services and one does not. Only the one without services accepts print commands, so it is
    preferred; a device with services is still used when it is the only match.
    """
    prefix = device_name_prefix.lower()
    discovered = await BleakScanner.discover(return_adv=True)

    candidates = []
    for device, advertisement in discovered.values():
        name = (device.name or advertisement.local_name or "").lower()
        if name.startswith(prefix):
            # "d11" is also a prefix of "D110-..." and "D11_H-...", so rank exact model names first.
            other_model = name.partition("-")[0] != prefix
            rank = (other_model, len(advertisement.service_uuids) > 0)
            candidates.append((rank, device))

    if not candidates:
        raise BLEException(f"Failed to find device {device_name_prefix}")
    return min(candidates, key=lambda candidate: candidate[0])[1]


async def scan_devices(device_name=None):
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
    def __init__(self, address=None):
        self.address = address
        self.client = None

    async def __aenter__(self):
        # Automatically connect if address is provided during initialization
        if self.address:
            self.client = BleakClient(self.address)
            if await self.client.connect():
                logger.info(f"Connected to {self.address}")
                return self
            else:
                raise BLEException(f"Failed to connect to the BLE device at {self.address}")
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if self.client:
            await self.client.disconnect()
            logger.info("Disconnected.")

    async def connect(self, address):
        if self.client is None:
            self.client = BleakClient(address)
        if not self.client.is_connected:
            return await self.client.connect()
        return False

    async def disconnect(self):
        if self.client and self.client.is_connected:
            await self.client.disconnect()

    async def write(self, data, char_uuid):
        if self.client and self.client.is_connected:
            await self.client.write_gatt_char(char_uuid, data)
        else:
            raise BLEException("BLE client is not connected.")

    async def start_notification(self, char_uuid, handler):
        if self.client and self.client.is_connected:
            await self.client.start_notify(char_uuid, handler)
        else:
            raise BLEException("BLE client is not connected.")

    async def stop_notification(self, char_uuid):
        if self.client and self.client.is_connected:
            await self.client.stop_notify(char_uuid)
        else:
            raise BLEException("BLE client is not connected.")
