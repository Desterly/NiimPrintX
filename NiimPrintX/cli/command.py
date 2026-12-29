import asyncio

import click
from bleak.exc import BleakError
from PIL import Image

from NiimPrintX.nimmy.bluetooth import find_device
from NiimPrintX.nimmy.exception import BLEException, PrinterException
from NiimPrintX.nimmy.helper import print_error, print_info, print_success
from NiimPrintX.nimmy.logger_config import get_logger, setup_logger
from NiimPrintX.nimmy.printer import InfoEnum, PrinterClient

logger = get_logger()

# Print head width of each model
MAX_WIDTH_PX = {"b1": 384, "b18": 384, "b21": 384, "d11": 96, "d11_h": 144, "d110": 96}


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.option(
    "-v",
    "--verbose",
    count=True,
    default=0,
    help="Log more and write nimmy.log; repeat for more detail (-vv, -vvv)",
)
@click.pass_context
def niimbot_cli(ctx, verbose):
    ctx.ensure_object(dict)
    ctx.obj["VERBOSE"] = verbose
    setup_logger(verbose)


@niimbot_cli.command("print")
@click.option(
    "-m",
    "--model",
    type=click.Choice(["b1", "b18", "b21", "d11", "d11_h", "d110"], False),
    default="d110",
    show_default=True,
    help="Niimbot printer model",
)
@click.option(
    "-d",
    "--density",
    type=click.IntRange(1, 5),
    default=3,
    show_default=True,
    help="Print density",
)
@click.option(
    "-n",
    "--quantity",
    type=click.IntRange(1, 65535),
    default=1,
    show_default=True,
    help="Print quantity",
)
@click.option(
    "--vo",
    "vertical_offset",
    default=0,
    show_default=True,
    help="Vertical offset in pixels",
)
@click.option(
    "--ho",
    "horizontal_offset",
    default=0,
    show_default=True,
    help="Horizontal offset in pixels",
)
@click.option(
    "-r",
    "--rotate",
    type=click.Choice(["0", "90", "180", "270"]),
    default="0",
    show_default=True,
    help="Image rotation (clockwise)",
)
@click.option(
    "-i",
    "--image",
    type=click.Path(exists=True, dir_okay=False),
    required=True,
    help="Image path",
)
def print_command(model, density, rotate, image, quantity, vertical_offset, horizontal_offset):
    logger.info("Niimbot Printing Start")

    max_width_px = MAX_WIDTH_PX[model]

    if model in ("b18", "d11", "d11_h", "d110") and density > 3:
        print_info(f"{model.upper()} supports density 1 to 3, using 3")
        density = 3

    try:
        with Image.open(image) as source:
            # PIL library rotates counterclockwise, so we need to multiply by -1
            label = source.rotate(-int(rotate), expand=True)
    except OSError as e:
        raise click.ClickException(f"Cannot read image: {e}") from e

    width = label.width + horizontal_offset
    if width > max_width_px:
        raise click.ClickException(
            f"Image is {width} px wide including the offset, but {model.upper()} prints at most {max_width_px} px"
        )
    _run(_print(model, density, label, quantity, vertical_offset, horizontal_offset))


def _run(coroutine):
    """Run a printer operation, reporting expected failures without a traceback."""
    try:
        asyncio.run(coroutine)
    except (BLEException, PrinterException, BleakError) as e:
        logger.opt(exception=e).debug("Operation failed")
        print_error(e)
        raise SystemExit(1) from e


async def _print(model, density, image, quantity, vertical_offset, horizontal_offset):
    print_info("Starting print job")
    device = await find_device(model)
    async with PrinterClient(device) as printer:
        print(f"Connected to {device.name}")
        await printer.print_image(
            image,
            density=density,
            quantity=quantity,
            vertical_offset=vertical_offset,
            horizontal_offset=horizontal_offset,
        )
    print_success("Print job completed")


@niimbot_cli.command("info")
@click.option(
    "-m",
    "--model",
    type=click.Choice(["b1", "b18", "b21", "d11", "d11_h", "d110"], False),
    default="d110",
    show_default=True,
    help="Niimbot printer model",
)
def info_command(model):
    logger.info("Niimbot Information")
    print_info("Niimbot Information")
    _run(_info(model))


async def _info(model):
    device = await find_device(model)
    async with PrinterClient(device) as printer:
        device_serial = await printer.get_info(InfoEnum.DEVICESERIAL)
        software_version = await printer.get_info(InfoEnum.SOFTVERSION)
        hardware_version = await printer.get_info(InfoEnum.HARDVERSION)
    print(f"Device Serial : {device_serial}")
    print(f"Software Version : {software_version}")
    print(f"Hardware Version : {hardware_version}")


cli = click.CommandCollection(sources=[niimbot_cli])
if __name__ == "__main__":
    niimbot_cli(obj={})
