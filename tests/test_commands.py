import asyncio

import pytest

from NiimPrintX.nimmy.exception import BLEException, CommandNotSupported, PrinterException
from NiimPrintX.nimmy.packet import NiimbotPacket
from NiimPrintX.nimmy.printer import RESPONSE_CODES, InfoEnum, PrinterClient, RequestCodeEnum


def raw(type_, data=b"\x01"):
    return NiimbotPacket(type_, data).to_bytes()


@pytest.fixture
async def printer(fake_bleak, device):
    async with PrinterClient(device) as client:
        yield client


def reply_with(printer, *packets):
    printer.transport.client.responder = lambda data: packets


def test_every_command_has_a_response_code():
    assert set(RESPONSE_CODES) == set(RequestCodeEnum) - {RequestCodeEnum.GET_INFO}


async def test_returns_matching_response(printer):
    reply_with(printer, raw(0x4B, b"\x12\x34"))
    assert await printer.get_info(InfoEnum.DEVICESERIAL) == "1234"


async def test_unrelated_notifications_are_not_taken_as_the_answer(printer):
    reply_with(printer, raw(0xD3, b"\x00"), raw(0xE4, b"\x01"))
    assert await printer.end_page_print() is True


async def test_timeout_raises_and_the_client_stays_usable(printer):
    with pytest.raises(PrinterException, match="START_PRINT"):
        await printer.send_command(RequestCodeEnum.START_PRINT, b"\x01", timeout=0.01)
    reply_with(printer, raw(0x02))
    assert await printer.start_print() is True


async def test_printer_errors_are_reported(printer):
    reply_with(printer, raw(0xDB, b"\x02"))
    with pytest.raises(PrinterException, match="out of paper"):
        await printer.start_print()


async def test_unsupported_command(printer):
    reply_with(printer, raw(0x00, b"\x00"))
    with pytest.raises(CommandNotSupported, match="GET_RFID"):
        await printer.get_rfid()


async def test_subscribes_once_per_connection(printer):
    reply_with(printer, raw(0x02))
    await printer.start_print()
    await printer.start_print()
    assert printer.transport.client.notify_starts == 1


async def test_reconnects_before_sending(printer, fake_bleak, monkeypatch):
    await printer.disconnect()

    original = fake_bleak.connect

    async def connect(self):
        self.responder = lambda data: [raw(0x02)]
        await original(self)

    monkeypatch.setattr(fake_bleak, "connect", connect)
    assert await printer.start_print() is True
    assert printer.transport.client.notify_starts == 1


async def test_concurrent_commands_do_not_mix_answers(printer):
    def responder(data):
        return [raw(0x02)] if data[2] == RequestCodeEnum.START_PRINT else [raw(0xF4, b"\x00")]

    printer.transport.client.responder = responder
    assert await asyncio.gather(printer.start_print(), printer.end_print()) == [True, False]


async def test_raw_writes_fail_when_disconnected(printer):
    await printer.disconnect()
    with pytest.raises(BLEException, match="not connected"):
        await printer.write_raw(NiimbotPacket(0x85, b"\x00"))


RFID = b"\x00\x02\x03\x04\x05\x06\x07\x08" + b"\x03123" + b"\x02SN" + b"\x00\xe6\x00\x05\x01"


@pytest.mark.parametrize("extra", [b"", b"\x00\x10"])
async def test_rfid(printer, extra):
    reply_with(printer, raw(0x1B, RFID + extra))
    assert await printer.get_rfid() == {
        "uuid": "0002030405060708",
        "barcode": "123",
        "serial": "SN",
        "used_len": 5,
        "total_len": 230,
        "type": 1,
    }


async def test_rfid_without_tag(printer):
    reply_with(printer, raw(0x1B, b"\x00"))
    assert await printer.get_rfid() is None


async def test_text_serial_number_is_decoded(printer):
    reply_with(printer, raw(0x4B, bytes.fromhex("46393139303132373737")))
    assert await printer.get_info(InfoEnum.DEVICESERIAL) == "F919012777"
