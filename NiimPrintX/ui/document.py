"""Labels as plain data, independent of Qt widgets, plus reading and writing .niim files.

All positions and sizes are in millimetres, so a design keeps its physical size when the printer
model, and with it the resolution, changes.
"""

import base64
import io
import json
import pickle
from dataclasses import asdict, dataclass, field
from pathlib import Path

from NiimPrintX.nimmy.models import MM_PER_INCH, MODELS

FORMAT_NAME = "niimprintx"
FORMAT_VERSION = 2


class DocumentError(Exception):
    """A file cannot be read as a label document."""


@dataclass
class TextItem:
    text: str = "New label"
    x: float = 0.0
    y: float = 0.0
    font: str = "Arial"
    height: float = 4.0  # Height of a capital letter
    spacing: float = 0.0  # Extra space between letters
    bold: bool = False
    italic: bool = False
    underline: bool = False
    # left, center, right, "edges" (blocks from edge to edge) or "justify" (blocks centered in equal
    # parts, to cut the label into pieces)
    align: str = "left"
    span: float = 0.0  # Width that "edges" and "justify" spread the text over
    kind: str = "text"

    def spread(self, length: float, margin: float) -> None:
        """Cover a label of this length, if the alignment asks for it."""
        if self.align == "justify":
            self.x, self.span = 0.0, length
        elif self.align == "edges":
            self.x, self.span = margin, max(length - 2 * margin, 1.0)


@dataclass
class ImageItem:
    png: str = ""  # Base64 PNG in its original resolution
    x: float = 0.0
    y: float = 0.0
    width: float = 10.0
    height: float = 10.0
    shading: bool = False  # Dither grey tones (photos) instead of pure black and white (icons)
    kind: str = "image"


@dataclass
class Label:
    items: list[TextItem | ImageItem] = field(default_factory=list)

    @property
    def title(self) -> str:
        """First line of the topmost text, to name the label in lists."""
        texts = sorted((item for item in self.items if item.kind == "text" and item.text.strip()), key=lambda i: i.y)
        return " ".join(texts[0].text.strip().splitlines()[0].split()) if texts else "Untitled label"


@dataclass
class Document:
    printer: str = "d11"
    size: tuple[float, float] = (40, 12)
    labels: list[Label] = field(default_factory=lambda: [Label()])

    def __post_init__(self):
        # One spelling, so equal documents also have equal JSON
        self.size = (float(self.size[0]), float(self.size[1]))

    def spread_justified_text(self, margin: float) -> None:
        """Let justified text cover the whole label again after the label size changed."""
        for label in self.labels:
            for item in label.items:
                if item.kind == "text":
                    item.spread(self.size[0], margin)

    def to_dict(self) -> dict:
        return {"format": FORMAT_NAME, "version": FORMAT_VERSION, **asdict(self)}

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)

    @classmethod
    def from_dict(cls, data: dict) -> "Document":
        try:
            if data["format"] != FORMAT_NAME:
                raise DocumentError("This is not a NiimPrintX label file.")
            if data["version"] > FORMAT_VERSION:
                raise DocumentError("This file was made with a newer version of NiimPrintX.")
            if data["printer"] not in MODELS:
                raise DocumentError(f"Unknown printer model: {data['printer']}")
            width, height = (float(value) for value in data["size"])
            if not (0 < width <= 500 and 0 < height <= 100):
                raise DocumentError("The label size in this file is not valid.")
            labels = [Label([_item_from_dict(item) for item in label["items"]]) for label in data["labels"]]
        except (KeyError, TypeError, ValueError) as e:
            raise DocumentError("This label file is damaged.") from e
        return cls(data["printer"], (width, height), labels or [Label()])

    @classmethod
    def from_json(cls, text: str) -> "Document":
        try:
            data = json.loads(text)
        except ValueError as e:
            raise DocumentError("This is not a NiimPrintX label file.") from e
        if not isinstance(data, dict):
            raise DocumentError("This is not a NiimPrintX label file.")
        return cls.from_dict(data)

    def save(self, path: str | Path) -> None:
        # Write next to the target and swap, so a crash cannot leave half a file behind
        path = Path(path)
        temporary = path.with_name(path.name + ".tmp")
        temporary.write_text(self.to_json(), encoding="utf-8")
        temporary.replace(path)

    @classmethod
    def load(cls, path: str | Path) -> "Document":
        raw = Path(path).read_bytes()
        if raw.lstrip()[:1] == b"{":
            try:
                return cls.from_json(raw.decode("utf-8"))
            except UnicodeDecodeError as e:
                raise DocumentError("This label file is damaged.") from e
        return _load_legacy(raw)


def _item_from_dict(data: dict) -> TextItem | ImageItem:
    kinds = {"text": TextItem, "image": ImageItem}
    item_type = kinds[data["kind"]]
    defaults = item_type()
    values = {}
    for name, default in asdict(defaults).items():
        value = data.get(name, default)
        if isinstance(default, float):
            value = float(value)
        elif not isinstance(value, type(default)):
            raise TypeError(f"{name} has the wrong type")
        values[name] = value
    if values["height"] <= 0 or values.get("width", 1) <= 0:
        raise ValueError("Items need a positive size")
    return item_type(**values)


class _PlainUnpickler(pickle.Unpickler):
    """Files from version 1 are pickles, which can run code when opened. Allow plain data only."""

    def find_class(self, module, name):
        raise DocumentError("This file contains more than label data, so it was not opened.")


# The old GUI placed labels in the middle of a canvas with this much space around them, in pixels
_LEGACY_PADDING = 150


def _load_legacy(raw: bytes) -> Document:
    try:
        data = _PlainUnpickler(io.BytesIO(raw)).load()
        printer = data["device"]
        model = MODELS[printer]
        size = tuple(float(part.strip().removesuffix("mm")) for part in data["current_label_size"].split(" x "))
        length, width = size

        def to_mm(pixels: float) -> float:
            return pixels / model.dpi * MM_PER_INCH

        def position(coords) -> tuple[float, float]:
            origin = _LEGACY_PADDING // 2
            return to_mm(coords[0] - origin), to_mm(coords[1] - origin)

        items = []
        for entry in data["text"].values():
            x, y = position(entry["coords"])
            props = entry["font_props"]
            lines = max(1, len(entry["content"].splitlines()))
            # The stored picture is the reliable record of how large the text was: its line height,
            # of which a capital letter takes up about 62 percent
            picture_height = _png_size(base64.b64decode(entry["font_image"]))[1] - 5
            items.append(
                TextItem(
                    text=entry["content"],
                    x=x,
                    y=y,
                    font=props["family"],
                    height=max(0.5, to_mm(picture_height / lines) * 0.62),
                    spacing=to_mm(float(props["kerning"])),
                    bold=props["weight"] == "bold",
                    italic=props["slant"] == "italic",
                    underline=bool(props["underline"]),
                )
            )
        for entry in data["image"].values():
            x, y = position(entry["coords"])
            image_width, image_height = _png_size(base64.b64decode(entry["image"]))
            items.append(ImageItem(entry["original_image"], x, y, to_mm(image_width), to_mm(image_height)))
    except DocumentError:
        raise
    except Exception as e:  # A damaged pickle can raise nearly anything
        raise DocumentError("This is not a NiimPrintX label file.") from e
    return Document(printer, (length, width), [Label(items)])


def _png_size(png: bytes) -> tuple[int, int]:
    if png[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    return int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")
