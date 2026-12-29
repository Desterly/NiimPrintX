import pytest
from PIL import Image

from NiimPrintX.nimmy.models import MODELS
from NiimPrintX.ui import render
from NiimPrintX.ui.document import ImageItem, Label, TextItem

pytestmark = pytest.mark.usefixtures("qapp")
D11 = MODELS["d11"]
SIZE = (40, 12)


def black_square(**kwargs):
    return ImageItem(render.pil_to_base64(Image.new("RGB", (10, 10), "black")), width=2, height=2, **kwargs)


def ink_box(image):
    return image.point(lambda value: 255 - value).getbbox()


def test_page_matches_the_print_head():
    page = render.print_image(Label(), D11, SIZE)
    assert page.size == (96, 320)
    assert ink_box(page) is None


def test_start_of_label_is_printed_first():
    # Top left of the label as read: after turning, first rows and the right end of the head
    assert ink_box(render.print_image(Label([black_square()]), D11, SIZE)) == (80, 0, 96, 16)


def test_offset_moves_the_print():
    label = Label([black_square(x=10, y=5)])
    left, top, _, _ = ink_box(render.print_image(label, D11, SIZE))
    moved_left, moved_top, _, _ = ink_box(render.print_image(label, D11, SIZE, offset=(-1, 1)))
    assert (moved_top - top, moved_left - left) == (-8, -8)


def test_label_wider_than_the_head_is_cropped_evenly():
    label = Label([black_square(x=0, y=6)])  # 2 mm in the middle of a 14 mm label
    left, _, right, _ = ink_box(render.print_image(label, D11, (30, 14)))
    assert abs((left + right) / 2 - 48) <= 1


@pytest.mark.parametrize("model", ["d11", "d11_h"])
def test_text_height_is_in_millimetres(model):
    model = MODELS[model]
    label = Label([TextItem("H", font="DejaVu Sans", height=5)])
    _, top, _, bottom = ink_box(render.qimage_to_pil(render.render_label(label, model, SIZE)).convert("L"))
    assert (bottom - top) / model.dpi * 25.4 == pytest.approx(5, abs=0.25)


def test_output_is_pure_black_and_white():
    grey = ImageItem(render.pil_to_base64(Image.new("L", (50, 50), 100)), width=8, height=8, shading=True)
    page = render.print_image(Label([grey, TextItem("Sg&", x=12)]), D11, SIZE)
    assert {value for _, value in page.getcolors()} == {0, 255}


def test_transparent_parts_stay_white():
    icon = ImageItem(render.pil_to_base64(Image.new("RGBA", (10, 10), (0, 0, 0, 0))), width=5, height=5)
    assert ink_box(render.print_image(Label([icon]), D11, SIZE)) is None


def test_alignment_label_has_its_frame_at_the_margin():
    left, top, right, bottom = ink_box(render.print_image(render.alignment_label(SIZE), D11, SIZE))
    assert (left, top, 96 - right, 320 - bottom) == pytest.approx((12, 12, 12, 12), abs=1)


@pytest.mark.parametrize(
    ("text", "blocks"),
    [
        ("#21 #22 #23", [["#21", "#22", "#23"]]),
        ("#21\t#22\t\t#23", [["#21", "#22", "#23"]]),
        ("Bin 1  Bin 2", [["Bin 1", "Bin 2"]]),
        ("Bin 1\tBin 2\nbig bolts\tnuts", [["Bin 1", "Bin 2"], ["big bolts", "nuts"]]),
        ("", [[]]),
    ],
)
def test_text_blocks(text, blocks):
    assert render.text_blocks(text) == blocks


def test_justified_text_can_be_cut_into_equal_pieces():
    item = TextItem("#21\t#22\t#23", font="DejaVu Sans", height=3, y=3, align="justify", span=40)
    drawn = render.qimage_to_pil(render.render_label(Label([item]), D11, SIZE)).convert("L")
    for number in range(3):
        start, end = round(320 * number / 3), round(320 * (number + 1) / 3)
        left, _, right, _ = ink_box(drawn.crop((start, 0, end, 96)))
        assert left > 5 and right < end - start - 5
        assert (left + right) / 2 == pytest.approx((end - start) / 2, abs=2.5)


def test_edge_to_edge_text_has_equal_gaps():
    item = TextItem("A BBB CC\nmiddle", font="DejaVu Sans", height=2, x=1.5, y=1, align="edges", span=37)
    placement = render.place_text(item, D11)
    first_line = placement.pieces[:3]
    ends = [(left, left + width) for left, _, _, width in first_line]
    assert ends[0][0] == 0
    assert ends[-1][1] == pytest.approx(placement.width)
    assert ends[1][0] - ends[0][1] == pytest.approx(ends[2][0] - ends[1][1])
    left, _, _, width = placement.pieces[3]
    assert left + width / 2 == pytest.approx(placement.width / 2)
