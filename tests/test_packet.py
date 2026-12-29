from NiimPrintX.nimmy.packet import NiimbotPacket, packet_to_int


def test_round_trip():
    raw = NiimbotPacket(0x40, b"\x0b").to_bytes()
    assert raw == bytes.fromhex("5555 40 01 0b 4a aaaa")
    packet = NiimbotPacket.from_bytes(raw)
    assert (packet.type, bytes(packet.data)) == (0x40, b"\x0b")


def test_packet_to_int_is_big_endian():
    assert packet_to_int(NiimbotPacket(0x49, b"\x01\x02")) == 0x0102
