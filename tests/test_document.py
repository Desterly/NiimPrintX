import base64
import io
import json
import os
import pickle

import pytest
from PIL import Image

from NiimPrintX.ui.document import Document, DocumentError, ImageItem, Label, TextItem


def png(width, height):
    buffer = io.BytesIO()
    Image.new("RGBA", (width, height), "black").save(buffer, "PNG")
    return base64.b64encode(buffer.getvalue()).decode()


def test_round_trip(tmp_path):
    document = Document("d110", (50, 14), [Label([TextItem("Ünï × 8", 1, 2)]), Label([ImageItem(png(2, 2), 3, 4)])])
    document.save(tmp_path / "a.niim")
    assert Document.load(tmp_path / "a.niim") == document
    assert [entry.name for entry in tmp_path.iterdir()] == ["a.niim"]


def test_title_is_first_line_of_topmost_text():
    assert Label([TextItem("below", y=5), TextItem("top\nmore", y=1)]).title == "top"
    assert Label().title == "Untitled label"


@pytest.mark.parametrize(
    "change",
    [
        {"format": "other"},
        {"version": 99},
        {"printer": "x9"},
        {"size": [0, 12]},
        {"size": "wide"},
        {"labels": [{"items": [{"kind": "script"}]}]},
        {"labels": [{"items": [{"kind": "text", "text": 5}]}]},
        {"labels": [{"items": [{"kind": "text", "height": -1}]}]},
    ],
)
def test_invalid_documents_are_rejected(change):
    with pytest.raises(DocumentError):
        Document.from_json(json.dumps(Document().to_dict() | change))


@pytest.mark.parametrize("raw", [b"", b"nonsense", b"{", b"\x80\x04.", pickle.dumps({"device": "d11"})])
def test_other_files_are_rejected(tmp_path, raw):
    path = tmp_path / "x.niim"
    path.write_bytes(raw)
    with pytest.raises(DocumentError):
        Document.load(path)


def test_version_1_file(tmp_path):
    data = {
        "device": "d110",
        "current_label_size": "30mm x 15mm",
        "text": {
            "3": {
                "content": "Hello",
                "coords": [75 + 80, 75 + 8],
                "font_props": {
                    "family": "Arial",
                    "size": 16,
                    "kerning": 0.0,
                    "weight": "bold",
                    "slant": "roman",
                    "underline": False,
                },
                "font_image": png(100, 45),
            }
        },
        "image": {"4": {"image": png(40, 80), "original_image": png(200, 400), "coords": [75, 75]}},
    }
    path = tmp_path / "old.niim"
    path.write_bytes(pickle.dumps(data))
    document = Document.load(path)
    assert (document.printer, document.size) == ("d110", (30, 15))
    text, image = document.labels[0].items
    assert (text.text, text.bold, text.italic) == ("Hello", True, False)
    assert (text.x, text.y, text.height) == pytest.approx((10.0, 1.0, 3.1), abs=0.05)
    assert (image.x, image.width, image.height) == pytest.approx((0, 5.0, 10.0), abs=0.05)


def test_version_1_file_cannot_run_code(tmp_path):
    marker = tmp_path / "ran"

    class Evil:
        def __reduce__(self):
            return os.mkdir, (str(marker),)

    path = tmp_path / "evil.niim"
    path.write_bytes(pickle.dumps({"device": Evil()}))
    with pytest.raises(DocumentError, match="more than label data"):
        Document.load(path)
    assert not marker.exists()
