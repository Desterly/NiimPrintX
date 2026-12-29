import pytest
from PIL import Image

from NiimPrintX.nimmy import printer as printer_module
from NiimPrintX.nimmy.exception import BLEException, PrinterException
from NiimPrintX.nimmy.packet import NiimbotPacket
from NiimPrintX.nimmy.printer import RESPONSE_CODES, PrinterClient, RequestCodeEnum

ROW = 0x85


class FakePrinter:
    """Answers commands like a D110: one label is finished per status request."""

    def __init__(self):
        self.received = []
        self.pages = 0
        self.stalled = False
        self.overrides = {}

    def __call__(self, data):
        packet = NiimbotPacket.from_bytes(data)
        self.received.append(packet)
        if packet.type == ROW:
            return []
        if packet.type in self.overrides:
            return [self.overrides[packet.type].to_bytes()]

        payload = b"\x01"
        if packet.type == RequestCodeEnum.GET_PRINT_STATUS:
            if not self.stalled:
                self.pages += 1
            payload = self.pages.to_bytes(2, "big") + b"\x64\x64"
        return [NiimbotPacket(min(RESPONSE_CODES[packet.type]), payload).to_bytes()]

    def types(self):
        return [packet.type for packet in self.received]


@pytest.fixture
async def job(fake_bleak, device):
    async with PrinterClient(device) as client:
        client.transport.client.responder = FakePrinter()
        yield client, client.transport.client.responder


def label():
    return Image.new("L", (16, 3), 255)


async def test_print_sequence(job):
    client, fake = job
    await client.print_image(label(), quantity=2)
    assert fake.types() == [
        RequestCodeEnum.SET_LABEL_DENSITY,
        RequestCodeEnum.SET_LABEL_TYPE,
        RequestCodeEnum.START_PRINT,
        RequestCodeEnum.START_PAGE_PRINT,
        RequestCodeEnum.SET_DIMENSION,
        RequestCodeEnum.SET_QUANTITY,
        ROW,
        ROW,
        ROW,
        RequestCodeEnum.END_PAGE_PRINT,
        RequestCodeEnum.GET_PRINT_STATUS,
        RequestCodeEnum.GET_PRINT_STATUS,
        RequestCodeEnum.END_PRINT,
    ]


async def test_announced_size_includes_offsets(job):
    client, fake = job
    await client.print_image(label(), vertical_offset=2, horizontal_offset=8)
    size = next(packet.data for packet in fake.received if packet.type == RequestCodeEnum.SET_DIMENSION)
    assert size == bytes([0, 5, 0, 24])
    assert fake.types().count(ROW) == 5


async def test_stalled_print_fails_and_ends_the_job(job, monkeypatch):
    client, fake = job
    fake.stalled = True
    monkeypatch.setattr(printer_module, "PRINT_STALL_TIMEOUT", 0.01)
    with pytest.raises(PrinterException, match="0 of 1"):
        await client.print_image(label())
    assert fake.types()[-1] == RequestCodeEnum.END_PRINT


async def test_error_code_in_status_fails_the_job(job):
    client, fake = job
    fake.overrides[RequestCodeEnum.GET_PRINT_STATUS] = NiimbotPacket(0xB3, bytes([0, 0, 0, 0, 0, 0, 2, 0, 0, 0]))
    with pytest.raises(PrinterException, match="out of paper"):
        await client.print_image(label())


async def test_unsupported_setting_does_not_stop_the_print(job):
    client, fake = job
    fake.overrides[RequestCodeEnum.SET_QUANTITY] = NiimbotPacket(0x00, b"\x00")
    await client.print_image(label())
    assert fake.types()[-1] == RequestCodeEnum.END_PRINT


async def test_lost_connection_fails_the_job(job, monkeypatch):
    client, fake = job
    monkeypatch.setattr(client.transport.client, "responder", fake)
    original = client.write_raw

    async def drop_then_write(packet):
        client.transport.client.is_connected = False
        await original(packet)

    monkeypatch.setattr(client, "write_raw", drop_then_write)
    with pytest.raises(BLEException, match="not connected"):
        await client.print_image(label())


@pytest.mark.parametrize("answers", [True, False], ids=["not-supported", "silent"])
async def test_old_d11_reports_finished_labels_itself(job, monkeypatch, answers):
    client, fake = job
    monkeypatch.setattr(printer_module, "STATUS_TIMEOUT", 0.01)

    def respond(data):
        replies = fake(data)
        if data[2] == RequestCodeEnum.GET_PRINT_STATUS:
            fake.pages = min(fake.pages, 2)
            page = NiimbotPacket(0xE0, fake.pages.to_bytes(2, "big")).to_bytes()
            return [page, NiimbotPacket(0x00, b"\x00").to_bytes()] if answers else [page]
        return replies

    client.transport.client.responder = respond
    await client.print_image(label(), quantity=2)
    assert fake.types().count(RequestCodeEnum.GET_PRINT_STATUS) == 2
    assert fake.types()[-1] == RequestCodeEnum.END_PRINT
