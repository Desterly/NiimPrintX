import pytest

from NiimPrintX.nimmy.exception import PrinterException
from NiimPrintX.nimmy.packet import NiimbotPacket, PacketReader, packet_to_int


def test_round_trip():
    raw = NiimbotPacket(0x40, b"\x0b").to_bytes()
    assert raw == bytes.fromhex("5555 40 01 0b 4a aaaa")
    packet = NiimbotPacket.from_bytes(raw)
    assert (packet.type, bytes(packet.data)) == (0x40, b"\x0b")


def test_packet_to_int_is_big_endian():
    assert packet_to_int(NiimbotPacket(0x49, b"\x01\x02")) == 0x0102


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "5555",
        "5555 40 05 0b 4a aaaa",  # shorter than its length byte says
        "5555 40 01 0b 4b aaaa",  # wrong checksum
        "5554 40 01 0b 4a aaaa",  # wrong head
        "5555 40 01 0b 4a aaab",  # wrong tail
    ],
)
def test_malformed_packets_are_rejected(raw):
    with pytest.raises(PrinterException):
        NiimbotPacket.from_bytes(bytes.fromhex(raw))


def types(packets):
    return [packet.type for packet in packets]


def test_reader_splits_bundled_packets():
    first, second = NiimbotPacket(0x04, b"\x01"), NiimbotPacket(0xD3, b"\x02")
    assert types(PacketReader().feed(first.to_bytes() + second.to_bytes())) == [0x04, 0xD3]


def test_reader_joins_fragments_byte_by_byte():
    reader = PacketReader()
    raw = NiimbotPacket(0xB3, b"\x00\x01\x64\x64").to_bytes()
    assert [types(reader.feed(raw[i : i + 1])) for i in range(len(raw))] == [[]] * (len(raw) - 1) + [[0xB3]]


def test_reader_recovers_after_garbage():
    good = NiimbotPacket(0x04, b"\x01").to_bytes()
    bad = bytearray(good)
    bad[-3] ^= 0xFF
    assert types(PacketReader().feed(b"\x00\x55" + bad + good)) == [0x04]
