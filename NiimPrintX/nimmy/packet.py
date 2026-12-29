from .exception import PrinterException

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
