import pytest
from PIL import Image

from NiimPrintX.nimmy.exception import PrinterException
from NiimPrintX.nimmy.printer import PrinterClient

HEADER = 6


def rows(image, **offsets):
    """Hex bitmap of every encoded row; set bits are printed black."""
    size, packets = PrinterClient(None)._encode_image(image, **offsets)
    packets = list(packets)
    assert size[1] == len(packets)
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


def test_positive_offsets_add_white_space():
    assert rows(label(8, 1, (0, 0)), horizontal_offset=8, vertical_offset=1) == ["0000", "0080"]


def test_negative_offsets_crop():
    assert rows(label(16, 2, (8, 1)), horizontal_offset=-8, vertical_offset=-1) == ["80"]


def test_offset_larger_than_the_image_is_rejected():
    with pytest.raises(PrinterException, match="offset"):
        rows(label(8, 8), vertical_offset=-8)


def test_transparency_prints_as_white():
    image = Image.new("RGBA", (8, 1), (0, 0, 0, 0))
    image.putpixel((0, 0), (0, 0, 0, 255))
    assert rows(image) == ["80"]
