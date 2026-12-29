from types import SimpleNamespace

import pytest
from click.testing import CliRunner
from PIL import Image

from NiimPrintX.cli import command
from NiimPrintX.nimmy.exception import BLEException

from .test_print_job import FakePrinter


@pytest.fixture
def image(tmp_path):
    path = tmp_path / "label.png"
    Image.new("L", (96, 10), 255).save(path)
    return str(path)


@pytest.fixture
def printer(fake_bleak, monkeypatch, device):
    """Make find_device return a connected fake printer."""
    fake = FakePrinter()

    async def find_device(model):
        return device

    original = fake_bleak.connect

    async def connect(self):
        self.responder = fake
        await original(self)

    monkeypatch.setattr(command, "find_device", find_device)
    monkeypatch.setattr(fake_bleak, "connect", connect)
    return SimpleNamespace(fake=fake, clients=fake_bleak.instances)


def run(*args):
    return CliRunner().invoke(command.niimbot_cli, args)


def test_print(printer, image):
    result = run("print", "-i", image)
    assert result.exit_code == 0, result.output
    assert "Print job completed" in result.output
    assert printer.clients[0].disconnects == 1


@pytest.mark.parametrize("args", [("print", "-i"), ("info",)])
def test_missing_printer_is_an_error(monkeypatch, image, args):
    async def find_device(model):
        raise BLEException("Failed to find device d110")

    monkeypatch.setattr(command, "find_device", find_device)
    result = run(*args, *([image] if args[0] == "print" else []))
    assert result.exit_code == 1
    assert "Failed to find device d110" in result.output


def test_too_wide_image_is_an_error(image):
    result = run("print", "-i", image, "--ho", "200")
    assert result.exit_code == 1
    assert "296 px" in result.output


def test_unreadable_image_is_an_error(tmp_path):
    path = tmp_path / "broken.png"
    path.write_text("nope")
    assert "Cannot read image" in run("print", "-i", str(path)).output


def test_quantity_must_be_positive(image):
    assert run("print", "-i", image, "-n", "0").exit_code == 2


def test_d11_print_head_is_96_pixels_wide(printer, image):
    assert run("print", "-m", "d11", "-i", image).exit_code == 0
    result = run("print", "-m", "D11", "-i", image, "--ho", "1")
    assert result.exit_code == 1
    assert "at most 96 px" in result.output
