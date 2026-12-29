from .exception import PrinterException
from .logger_config import get_logger

logger = get_logger()

HEAD = b"\x55\x55"
TAIL = b"\xaa\xaa"
# head + type + length + checksum + tail
OVERHEAD = len(HEAD) + 1 + 1 + 1 + len(TAIL)


def packet_to_int(x):
    return int.from_bytes(x.data, "big")


class NiimbotPacket:
    def __init__(self, type_, data):
        self.type = type_
        self.data = data

    @classmethod
    def from_bytes(cls, pkt):
        """Decode exactly one packet, raising PrinterException if it is malformed."""
        pkt = bytes(pkt)
        if len(pkt) < OVERHEAD or len(pkt) != OVERHEAD + pkt[3]:
            raise PrinterException(f"Invalid packet length: {pkt.hex()}")
        if not (pkt.startswith(HEAD) and pkt.endswith(TAIL)):
            raise PrinterException(f"Invalid packet framing: {pkt.hex()}")

        packet = cls(pkt[2], pkt[4:-3])
        if packet.checksum != pkt[-3]:
            raise PrinterException(f"Invalid packet checksum: {pkt.hex()}")
        return packet

    @property
    def checksum(self):
        checksum = self.type ^ len(self.data)
        for i in self.data:
            checksum ^= i
        return checksum

    def to_bytes(self):
        return bytes((*HEAD, self.type, len(self.data), *self.data, self.checksum, *TAIL))

    def __repr__(self):
        return f"<NiimbotPacket type={self.type} data={self.data}>"


class PacketReader:
    """Reassembles packets from BLE notifications.

    One notification may carry several packets, and one packet may be split over several
    notifications.
    """

    def __init__(self):
        self._buffer = bytearray()

    def reset(self):
        self._buffer.clear()

    def feed(self, data):
        """Add received bytes and return the packets that are now complete."""
        self._buffer += data
        packets = []
        while True:
            start = self._buffer.find(HEAD)
            if start < 0:
                # Keep a trailing 0x55: it may be the first half of a header
                del self._buffer[: -1 if self._buffer.endswith(HEAD[:1]) else None]
                return packets
            del self._buffer[:start]

            if len(self._buffer) < 4:
                return packets
            size = OVERHEAD + self._buffer[3]
            if len(self._buffer) < size:
                return packets
            try:
                packets.append(NiimbotPacket.from_bytes(self._buffer[:size]))
                del self._buffer[:size]
            except PrinterException as e:
                logger.warning(f"Skipping malformed data: {e}")
                del self._buffer[:1]
