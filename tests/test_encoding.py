from PIL import Image

from NiimPrintX.nimmy.printer import PrinterClient

HEADER = 6


def rows(image, **offsets):
    """Hex bitmap of every encoded row; set bits are printed black."""
    packets = list(PrinterClient(None)._encode_image(image, **offsets))
    assert [int.from_bytes(packet.data[:2], "big") for packet in packets] == list(range(len(packets)))
    return [packet.data[HEADER:].hex() for packet in packets]


def label(width, height, *black):
    image = Image.new("L", (width, height), 255)
    for position in black:
        image.putpixel(position, 0)
    return image


def test_black_pixels_become_set_bits():
    assert rows(label(8, 2, (0, 0), (7, 1))) == ["80", "01"]


def test_width_that_is_not_a_multiple_of_eight_is_not_shifted():
    assert rows(label(10, 1, (0, 0), (9, 0))) == ["8040"]
