"""Draws labels, on screen and as the black and white bitmap the printer receives.

The drawing unit is one printer dot, so what the editor shows is what gets printed.
"""

import base64
import functools
import io
import re
from dataclasses import dataclass

from PIL import Image
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QFont, QFontMetricsF, QImage, QPainter, QPainterPath

from NiimPrintX.nimmy.models import PrinterModel

from .document import ImageItem, Label, TextItem

MIN_FONT_PX = 4


@functools.lru_cache(maxsize=256)
def _cap_height_ratio(family: str, bold: bool, italic: bool) -> float:
    """Height of a capital letter as a fraction of the font size."""
    ratio = QFontMetricsF(_font(family, 200, bold, italic)).capHeight() / 200
    return ratio if 0.3 < ratio < 1.2 else 0.7


def _font(family: str, pixels: int, bold: bool, italic: bool, spacing: float = 0) -> QFont:
    font = QFont(family)
    font.setPixelSize(pixels)
    font.setBold(bold)
    font.setItalic(italic)
    font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return font


def text_blocks(text: str) -> list[list[str]]:
    """Split every line into the blocks that justified text spreads out.

    Tabs separate blocks if there are any, else runs of spaces, else single spaces. That way
    "Bin 1  Bin 2" is two blocks and "#21 #22 #23" is three.
    """
    separator = r"\t+" if "\t" in text else r" {2,}" if re.search(r"\S {2,}\S", text) else r" +"
    return [[block.strip() for block in re.split(separator, line) if block.strip()] for line in text.split("\n")]


@dataclass
class TextPlacement:
    font: QFont
    metrics: QFontMetricsF
    pieces: list[tuple[float, float, str, float]]  # Left, baseline, text and width
    width: float
    height: float
    columns: int = 1  # Equal parts of the label, when it will be cut
    fill: float = 0.0  # Share of the available width the fullest line takes up; more than 1 is too wide


def place_text(item: TextItem, model: PrinterModel) -> TextPlacement:
    per_mm = model.dpi / 25.4
    ratio = _cap_height_ratio(item.font, item.bold, item.italic)
    pixels = max(MIN_FONT_PX, round(item.height * per_mm / ratio))
    font = _font(item.font, pixels, item.bold, item.italic, item.spacing * per_mm)
    metrics = QFontMetricsF(font)
    lines = item.text.split("\n")
    height = metrics.height() + (len(lines) - 1) * metrics.lineSpacing()

    def baseline(number: int) -> float:
        return metrics.ascent() + number * metrics.lineSpacing()

    if item.align == "edges" and item.span > 0:
        total_width = item.span * per_mm
        placement = TextPlacement(font, metrics, [], total_width, height)
        for number, blocks in enumerate(text_blocks(item.text)):
            block_widths = [metrics.horizontalAdvance(block) for block in blocks]
            free = total_width - sum(block_widths)
            needed = sum(block_widths) + metrics.horizontalAdvance(" ") * (len(blocks) - 1)
            placement.fill = max(placement.fill, needed / total_width)
            # A single block has nothing to be spread from, so it goes in the middle
            left = free / 2 if len(blocks) == 1 else 0.0
            for block, width in zip(blocks, block_widths, strict=True):
                placement.pieces.append((left, baseline(number), block, width))
                left += width + free / max(len(blocks) - 1, 1)
        return placement

    if item.align == "justify" and item.span > 0:
        total_width = item.span * per_mm
        placement = TextPlacement(font, metrics, [], total_width, height)
        for number, blocks in enumerate(text_blocks(item.text)):
            placement.columns = max(placement.columns, len(blocks))
            for position, block in enumerate(blocks):
                part = total_width / len(blocks)
                width = metrics.horizontalAdvance(block)
                left = part * (position + 0.5) - width / 2
                placement.pieces.append((left, baseline(number), block, width))
                placement.fill = max(placement.fill, width / part)
        return placement

    lines = [line.expandtabs(4) for line in lines]
    widths = [metrics.horizontalAdvance(line) for line in lines]
    total_width = max([1.0, *widths])
    pieces = []
    for number, (line, width) in enumerate(zip(lines, widths, strict=True)):
        left = {"center": (total_width - width) / 2, "right": total_width - width}.get(item.align, 0.0)
        pieces.append((left, baseline(number), line, width))
    return TextPlacement(font, metrics, pieces, total_width, height)


def text_layout(item: TextItem, model: PrinterModel) -> tuple[QPainterPath, QRectF]:
    """Return the outline of the text and the box it occupies, in dots from the item's corner."""
    placement = place_text(item, model)
    path = QPainterPath()
    path.setFillRule(Qt.FillRule.WindingFill)
    for left, baseline, text, width in placement.pieces:
        path.addText(left, baseline, placement.font, text)
        if item.underline and width:
            thickness = max(1.0, placement.metrics.lineWidth())
            path.addRect(QRectF(left, baseline + placement.metrics.underlinePos(), width, thickness))
    return path, QRectF(0, 0, placement.width, placement.height)


@functools.lru_cache(maxsize=64)
def image_bitmap(png: str, width: int, height: int, shading: bool) -> QImage:
    """Scale a picture to its printed size and reduce it to black dots on transparent."""
    with Image.open(io.BytesIO(base64.b64decode(png))) as source:
        picture = source.convert("RGBA").resize((width, height), Image.Resampling.LANCZOS)
    background = Image.new("RGBA", picture.size, "white")
    grey = Image.alpha_composite(background, picture).convert("L")
    if shading:
        ink = grey.convert("1").convert("L").point(lambda value: 255 - value)
    else:
        ink = grey.point(lambda value: 255 if value < 128 else 0)
    black = Image.new("RGBA", picture.size, (0, 0, 0, 255))
    black.putalpha(ink)
    return pil_to_qimage(black)


def image_size(item: ImageItem, model: PrinterModel) -> tuple[int, int]:
    return max(1, model.dots(item.width)), max(1, model.dots(item.height))


def paint_item(painter: QPainter, item: TextItem | ImageItem, model: PrinterModel) -> None:
    if isinstance(item, TextItem):
        painter.fillPath(text_layout(item, model)[0], Qt.GlobalColor.black)
    elif item.png:
        painter.drawImage(0, 0, image_bitmap(item.png, *image_size(item, model), item.shading))


def render_label(label: Label, model: PrinterModel, size: tuple[float, float], *, smooth: bool = False) -> QImage:
    """Draw a label the way it is read, one pixel per printer dot."""
    image = QImage(model.dots(size[0]), model.dots(size[1]), QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.white)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, smooth)
    for item in label.items:
        painter.save()
        painter.translate(round(item.x / 25.4 * model.dpi), round(item.y / 25.4 * model.dpi))
        paint_item(painter, item, model)
        painter.restore()
    painter.end()
    return image


def print_image(
    label: Label, model: PrinterModel, size: tuple[float, float], offset: tuple[float, float] = (0, 0)
) -> Image.Image:
    """Return the label as the printer needs it: black and white, start of the label at the top.

    ``offset`` moves the print along and across the label, in mm, to correct the printer's alignment.
    """
    drawn = qimage_to_pil(render_label(label, model, size)).convert("L")
    page = Image.new("L", drawn.size, 255)
    page.paste(drawn, (model.dots(offset[0]), model.dots(offset[1])))
    page = page.point(lambda value: 0 if value < 128 else 255).rotate(-90, expand=True)

    # Labels can be wider than the print head, which sits in the middle of the paper
    if page.width > model.head_px:
        left = (page.width - model.head_px) // 2
        page = page.crop((left, 0, left + model.head_px, page.height))
    return page


def alignment_label(size: tuple[float, float]) -> Label:
    """A test label: a frame 1.5 mm from the edge and a cross in the middle."""
    dots_per_mm = 20
    width, height = round(size[0] * dots_per_mm), round(size[1] * dots_per_mm)
    picture = Image.new("L", (width, height), 255)
    margin, line = 30, 5
    picture.paste(0, (margin, margin, width - margin, height - margin))
    picture.paste(255, (margin + line, margin + line, width - margin - line, height - margin - line))
    middle_x, middle_y = width // 2, height // 2
    picture.paste(0, (middle_x - 40, middle_y - line // 2, middle_x + 40, middle_y + line // 2 + 1))
    picture.paste(0, (middle_x - line // 2, middle_y - 40, middle_x + line // 2 + 1, middle_y + 40))
    return Label([ImageItem(pil_to_base64(picture), 0, 0, size[0], size[1])])


def pil_to_base64(image: Image.Image) -> str:
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return base64.b64encode(buffer.getvalue()).decode("ascii")


def pil_to_qimage(image: Image.Image) -> QImage:
    data = image.convert("RGBA").tobytes()
    # copy() detaches from the temporary bytes object
    return QImage(data, image.width, image.height, image.width * 4, QImage.Format.Format_RGBA8888).copy()


def qimage_to_pil(image: QImage) -> Image.Image:
    image = image.convertToFormat(QImage.Format.Format_RGBA8888)
    return Image.frombytes(
        "RGBA", (image.width(), image.height()), bytes(image.constBits()), "raw", "RGBA", image.bytesPerLine()
    )
