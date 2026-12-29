import asyncio
import contextlib
import enum
import math
import struct
import time
from collections.abc import Awaitable, Iterator

from bleak.backends.device import BLEDevice
from PIL import Image, ImageOps

from .bluetooth import BLETransport
from .exception import BLEException, CommandNotSupported, PrinterException, ResponseTimeout
from .logger_config import get_logger
from .packet import NiimbotPacket, PacketReader, packet_to_int

logger = get_logger()


class InfoEnum(enum.IntEnum):
    DENSITY = 1
    PRINTSPEED = 2
    LABELTYPE = 3
    LANGUAGETYPE = 6
    AUTOSHUTDOWNTIME = 7
    DEVICETYPE = 8
    SOFTVERSION = 9
    BATTERY = 10
    DEVICESERIAL = 11
    HARDVERSION = 12


class RequestCodeEnum(enum.IntEnum):
    GET_INFO = 64  # 0x40
    GET_RFID = 26  # 0x1A
    HEARTBEAT = 220  # 0xDC
    SET_LABEL_TYPE = 35  # 0x23
    SET_LABEL_DENSITY = 33  # 0x21
    START_PRINT = 1  # 0x01
    END_PRINT = 243  # 0xF3
    START_PAGE_PRINT = 3  # 0x03
    END_PAGE_PRINT = 227  # 0xE3
    ALLOW_PRINT_CLEAR = 32  # 0x20
    SET_DIMENSION = 19  # 0x13
    SET_QUANTITY = 21  # 0x15
    GET_PRINT_STATUS = 163  # 0xA3


# Packet types the printer answers with. Protocol reference: https://github.com/MultiMote/niimbluelib
RESPONSE_CODES = {
    RequestCodeEnum.GET_RFID: {0x1B},
    RequestCodeEnum.HEARTBEAT: {0xD9, 0xDD, 0xDE, 0xDF},
    RequestCodeEnum.SET_LABEL_TYPE: {0x33},
    RequestCodeEnum.SET_LABEL_DENSITY: {0x31},
    RequestCodeEnum.START_PRINT: {0x02},
    RequestCodeEnum.END_PRINT: {0xF4},
    RequestCodeEnum.START_PAGE_PRINT: {0x04},
    RequestCodeEnum.END_PAGE_PRINT: {0xE4},
    RequestCodeEnum.ALLOW_PRINT_CLEAR: {0x30},
    RequestCodeEnum.SET_DIMENSION: {0x14},
    RequestCodeEnum.SET_QUANTITY: {0x16},
    RequestCodeEnum.GET_PRINT_STATUS: {0xB3},
}

# Seconds a print job may go without any progress before it is considered failed
PRINT_STALL_TIMEOUT = 30
# Seconds to wait for each status answer; some printers never send one
STATUS_TIMEOUT = 2

RESPONSE_NOT_SUPPORTED = 0x00
RESPONSE_PRINT_ERROR = 0xDB
# Sent unasked by the original D11 firmware whenever a label is finished
NOTIFICATION_PAGE_INDEX = 0xE0

PRINT_ERRORS = {
    0x01: "cover is open",
    0x02: "out of paper",
    0x03: "battery is low",
    0x04: "battery fault",
    0x05: "cancelled on the printer",
    0x06: "invalid print data",
    0x07: "printer is overheated",
    0x08: "paper feed fault",
    0x09: "printer is busy",
    0x0A: "print head is missing",
    0x0B: "printer is too cold",
    0x0C: "print head is loose",
    0x10: "wrong paper",
    0x11: "label type was rejected",
    0x13: "print density was rejected",
}


def print_error_message(code: int) -> str:
    return f"Printer error {code}: {PRINT_ERRORS.get(code, 'unknown error')}"


class PrinterClient:
    def __init__(self, device: BLEDevice):
        self.char_uuid: str | None = None
        self.device = device
        self.transport = BLETransport()
        self._reader = PacketReader()
        self._command_lock = asyncio.Lock()
        self._page_index = 0  # Last finished label announced by the printer
        # Expected response types and future of the command in flight
        self._pending: tuple[set[int], asyncio.Future[NiimbotPacket]] | None = None

    async def __aenter__(self):
        await self.connect()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.disconnect()

    async def connect(self) -> bool:
        """Connect and subscribe to the printer's responses; raises if either step fails."""
        if self.transport.is_connected:
            return True

        await self.transport.connect(self.device)
        try:
            if not self.char_uuid:
                await self.find_characteristics()
            self._reader.reset()
            await self.transport.start_notification(self.char_uuid, self.notification_handler)
        except BaseException:  # Also when cancelled: nobody else knows about this connection yet
            await self.transport.disconnect()
            raise
        logger.info(f"Successfully connected to {self.device.name}")
        return True

    async def disconnect(self) -> None:
        await self.transport.disconnect()
        logger.info(f"Printer {self.device.name} disconnected.")

    async def find_characteristics(self) -> None:
        """Find the characteristic for print data: the only one of its service, with these properties."""
        required = {"read", "write-without-response", "notify"}
        for service in self.transport.client.services:
            if len(service.characteristics) == 1:
                characteristic = service.characteristics[0]
                if required <= set(characteristic.properties):
                    self.char_uuid = characteristic.uuid
        if not self.char_uuid:
            raise PrinterException("Cannot find bluetooth characteristics.")

    async def send_command(self, request_code: int, data: bytes, timeout: float = 10) -> NiimbotPacket:
        """Send a command and return the printer's response.

        Raises PrinterException if the printer reports an error or does not answer in time, and
        BLEException if the connection fails.
        """
        request_code = RequestCodeEnum(request_code)
        if request_code == RequestCodeEnum.GET_INFO:
            expected = {request_code + data[0]}
        else:
            expected = RESPONSE_CODES[request_code]

        async with self._command_lock:
            if not self.transport.is_connected:
                await self.connect()

            response = asyncio.get_running_loop().create_future()
            # Register before writing: the answer can arrive before write() returns
            self._pending = (expected | {RESPONSE_NOT_SUPPORTED, RESPONSE_PRINT_ERROR}, response)
            try:
                await self.transport.write(NiimbotPacket(request_code, data).to_bytes(), self.char_uuid)
                logger.debug(f"Printer command sent - {request_code.name}")
                packet = await asyncio.wait_for(response, timeout)
            except TimeoutError as e:
                raise ResponseTimeout(f"Printer did not respond to {request_code.name}") from e
            finally:
                self._pending = None

        if packet.type == RESPONSE_NOT_SUPPORTED:
            raise CommandNotSupported(f"Printer does not support {request_code.name}")
        if packet.type == RESPONSE_PRINT_ERROR:
            raise PrinterException(print_error_message(packet.data[0] if packet.data else 0))
        return packet

    async def write_raw(self, packet: NiimbotPacket) -> None:
        """Send a packet that the printer does not answer.

        This never reconnects: the packets belong to a print job, which does not survive a dropped
        connection.
        """
        await self.transport.write(packet.to_bytes(), self.char_uuid)

    async def write_no_notify(self, request_code: int, data: bytes) -> None:
        await self.write_raw(NiimbotPacket(request_code, data))

    def notification_handler(self, sender, data: bytearray) -> None:
        logger.trace(f"Notification: {data}")
        for packet in self._reader.feed(data):
            if packet.type == NOTIFICATION_PAGE_INDEX and len(packet.data) == 2:
                self._page_index = packet_to_int(packet)
            if self._pending:
                expected, response = self._pending
                if packet.type in expected and not response.done():
                    response.set_result(packet)
                    continue
            # Printers also send packets nobody asked for, such as progress while printing
            logger.debug(f"Ignoring unexpected packet: {packet}")

    async def print_image(
        self,
        image: Image.Image,
        density: int = 3,
        quantity: int = 1,
        vertical_offset: int = 0,
        horizontal_offset: int = 0,
    ) -> None:
        # Encode first: offsets change the size that has to be announced to the printer
        size, packets = self._encode_image(image, vertical_offset, horizontal_offset)

        await self._configure("density", self.set_label_density(density))
        await self._configure("label type", self.set_label_type(1))
        self._page_index = 0
        await self.start_print()
        try:
            await self.start_page_print()
            await self.set_dimension(size[1], size[0])
            await self._configure("quantity", self.set_quantity(quantity))

            for pkt in packets:
                await self.write_raw(pkt)
                # Adding a short delay or status check here can help manage buffer issues
                await asyncio.sleep(0.01)  # Adjust the delay as needed based on printer feedback

            await self._finish_page()
            await self._wait_until_printed(quantity)
        except BaseException:
            # Do not leave the printer waiting for the rest of an abandoned job
            if self.transport.is_connected:
                with contextlib.suppress(BLEException, PrinterException):
                    await self.end_print()
            raise
        await self.end_print()

    async def _configure(self, name: str, command: Awaitable[bool]) -> None:
        """Await a setup command; a printer that lacks or refuses the setting can still print."""
        try:
            if not await command:
                logger.warning(f"Printer did not accept the {name} setting")
        except CommandNotSupported:
            logger.warning(f"Printer does not support the {name} setting")

    async def _finish_page(self) -> None:
        deadline = time.monotonic() + PRINT_STALL_TIMEOUT
        while not await self.end_page_print():
            if time.monotonic() > deadline:
                raise PrinterException("Printer did not accept the end of the page.")
            await asyncio.sleep(0.05)

    async def _wait_until_printed(self, quantity: int) -> None:
        """Poll until all copies are printed; fail if the printer stops making progress."""
        last_status = None
        deadline = time.monotonic() + PRINT_STALL_TIMEOUT
        while True:
            try:
                status = await self.get_print_status()
            except (CommandNotSupported, ResponseTimeout):
                # The original D11 firmware announces finished labels instead of answering
                status = {"page": self._page_index}
            if status["page"] >= quantity:
                return
            if status != last_status:
                last_status = status
                deadline = time.monotonic() + PRINT_STALL_TIMEOUT
            elif time.monotonic() > deadline:
                raise PrinterException(f"Printing stopped after {status['page']} of {quantity} labels.")
            await asyncio.sleep(0.1)

    def _encode_image(
        self, image: Image.Image, vertical_offset: int = 0, horizontal_offset: int = 0
    ) -> tuple[tuple[int, int], Iterator[NiimbotPacket]]:
        """Return the size in pixels and the row packets of the image in printer format."""
        # Transparent areas are blank label, not black
        if image.has_transparency_data:
            image = image.convert("RGBA")
            background = Image.new("RGBA", image.size, "white")
            image = Image.alpha_composite(background, image)

        # Convert the image to monochrome
        img = ImageOps.invert(image.convert("L")).convert("1")

        # Positive offsets add blank space at the left/top, negative ones cut the image there.
        # The image is inverted at this point, so 0 is white.
        if horizontal_offset or vertical_offset:
            size = (img.width + horizontal_offset, img.height + vertical_offset)
            if min(size) <= 0:
                raise PrinterException("The offset moves the whole image off the label.")
            canvas = Image.new("1", size, 0)
            canvas.paste(img, (horizontal_offset, vertical_offset))
            img = canvas

        return img.size, self._encode_rows(img)

    @staticmethod
    def _encode_rows(img: Image.Image) -> Iterator[NiimbotPacket]:
        # Mode "1" packs 8 pixels per byte, most significant bit first, and pads each row on the right
        bitmap = img.tobytes()
        stride = math.ceil(img.width / 8)
        for y in range(img.height):
            line_data = bitmap[y * stride : (y + 1) * stride]
            counts = (0, 0, 0)  # It seems like you can always send zeros
            header = struct.pack(">H3BB", y, *counts, 1)
            yield NiimbotPacket(0x85, header + line_data)

    async def get_info(self, key: InfoEnum) -> str | float:
        response = await self.send_command(RequestCodeEnum.GET_INFO, bytes((key,)))

        match key:
            case InfoEnum.DEVICESERIAL:
                # Most printers send the serial as text, some older ones as a few raw bytes
                if len(response.data) >= 8 and response.data.isascii():
                    return response.data.decode("ascii").strip("\x00 ")
                return response.data.hex()
            case InfoEnum.SOFTVERSION:
                return packet_to_int(response) / 100
            case InfoEnum.HARDVERSION:
                return packet_to_int(response) / 100
            case _:
                return packet_to_int(response)

    async def get_rfid(self) -> dict[str, str | int] | None:
        packet = await self.send_command(RequestCodeEnum.GET_RFID, b"\x01")
        data = packet.data

        if len(data) <= 1:  # No tag
            return None
        uuid = data[0:8].hex()
        idx = 8

        barcode_len = data[idx]
        idx += 1
        barcode = data[idx : idx + barcode_len].decode()

        idx += barcode_len
        serial_len = data[idx]
        idx += 1
        serial = data[idx : idx + serial_len].decode()

        idx += serial_len
        # Newer firmware appends more fields
        total_len, used_len, type_ = struct.unpack_from(">HHB", data, idx)
        return {
            "uuid": uuid,
            "barcode": barcode,
            "serial": serial,
            "used_len": used_len,
            "total_len": total_len,
            "type": type_,
        }

    async def heartbeat(self) -> dict[str, int | None]:
        packet = await self.send_command(RequestCodeEnum.HEARTBEAT, b"\x01")
        closing_state = None
        power_level = None
        paper_state = None
        rfid_read_state = None

        match len(packet.data):
            case 20:
                paper_state = packet.data[18]
                rfid_read_state = packet.data[19]
            case 13:
                closing_state = packet.data[9]
                power_level = packet.data[10]
                paper_state = packet.data[11]
                rfid_read_state = packet.data[12]
            case 19:
                closing_state = packet.data[15]
                power_level = packet.data[16]
                paper_state = packet.data[17]
                rfid_read_state = packet.data[18]
            case 10:
                closing_state = packet.data[8]
                power_level = packet.data[9]
                rfid_read_state = packet.data[8]
            case 9:
                closing_state = packet.data[8]

        return {
            "closing_state": closing_state,
            "power_level": power_level,
            "paper_state": paper_state,
            "rfid_read_state": rfid_read_state,
        }

    async def set_label_type(self, n: int) -> bool:
        if not 1 <= n <= 3:
            raise ValueError(f"Label type must be 1 to 3, not {n}")
        packet = await self.send_command(RequestCodeEnum.SET_LABEL_TYPE, bytes((n,)))
        return bool(packet.data[0])

    async def set_label_density(self, n: int) -> bool:
        if not 1 <= n <= 5:  # The supported maximum depends on the model
            raise ValueError(f"Density must be 1 to 5, not {n}")
        packet = await self.send_command(RequestCodeEnum.SET_LABEL_DENSITY, bytes((n,)))
        return bool(packet.data[0])

    async def start_print(self) -> bool:
        packet = await self.send_command(RequestCodeEnum.START_PRINT, b"\x01")
        return bool(packet.data[0])

    async def end_print(self) -> bool:
        packet = await self.send_command(RequestCodeEnum.END_PRINT, b"\x01")
        return bool(packet.data[0])

    async def start_page_print(self) -> bool:
        packet = await self.send_command(RequestCodeEnum.START_PAGE_PRINT, b"\x01")
        return bool(packet.data[0])

    async def end_page_print(self) -> bool:
        packet = await self.send_command(RequestCodeEnum.END_PAGE_PRINT, b"\x01")
        return bool(packet.data[0])

    async def allow_print_clear(self) -> bool:
        packet = await self.send_command(RequestCodeEnum.ALLOW_PRINT_CLEAR, b"\x01")
        return bool(packet.data[0])

    async def set_dimension(self, height: int, width: int) -> bool:
        packet = await self.send_command(RequestCodeEnum.SET_DIMENSION, struct.pack(">HH", height, width))
        return bool(packet.data[0])

    async def set_quantity(self, n: int) -> bool:
        packet = await self.send_command(RequestCodeEnum.SET_QUANTITY, struct.pack(">H", n))
        return bool(packet.data[0])

    async def get_print_status(self) -> dict[str, int]:
        packet = await self.send_command(RequestCodeEnum.GET_PRINT_STATUS, b"\x01", STATUS_TIMEOUT)
        # Longer responses carry an error code
        if len(packet.data) == 10 and packet.data[6]:
            raise PrinterException(print_error_message(packet.data[6]))
        page, progress1, progress2 = struct.unpack(">HBB", packet.data[:4])
        return {"page": page, "progress1": progress1, "progress2": progress2}
