"""Runs the asynchronous printer client next to the Qt event loop."""

import asyncio
import threading
from collections.abc import Coroutine

from loguru import logger
from PIL import Image
from PySide6.QtCore import QObject, Signal

from NiimPrintX.nimmy.bluetooth import find_device
from NiimPrintX.nimmy.exception import BLEException, DeviceNotFound, PrinterException
from NiimPrintX.nimmy.models import MODELS
from NiimPrintX.nimmy.printer import PrinterClient

DISCONNECTED, CONNECTING, CONNECTED, PRINTING = "disconnected", "connecting", "connected", "printing"


class PrinterService(QObject):
    """Talks to one printer from a background thread and reports back through signals."""

    state_changed = Signal(str)
    battery_changed = Signal(object)  # Percentage, or None when the printer does not tell
    failed = Signal(str)
    printed = Signal(object)  # The tag given to print_pages

    HEARTBEAT_SECONDS = 5
    CLOSE_SECONDS = 8

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.state = DISCONNECTED
        self.model = ""  # Model of the current connection
        self._client: PrinterClient | None = None
        self._heartbeat: asyncio.Task | None = None
        self._loop = asyncio.new_event_loop()
        self._lock = asyncio.Lock()
        self._tasks: set[asyncio.Task] = set()  # Running and waiting operations
        self._thread = threading.Thread(target=self._run, name="printer", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._loop.run_forever()
        self._loop.close()

    # Called from the GUI thread

    def connect_to(self, model: str) -> None:
        self._submit(self._connect(model))

    def disconnect_printer(self) -> None:
        self._submit(self._disconnect())

    def print_pages(self, model: str, pages: list[Image.Image], copies: int, density: int, tag: object = None) -> None:
        self._submit(self._print(model, pages, copies, density, tag))

    def close(self) -> None:
        """Release the printer and stop the thread."""
        if not self._thread.is_alive():
            return
        try:
            asyncio.run_coroutine_threadsafe(self._shut_down(), self._loop).result(timeout=self.CLOSE_SECONDS)
        except Exception as e:  # Closing must always succeed
            logger.warning(f"Printer did not disconnect cleanly: {e!r}")
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join(timeout=2)

    def _submit(self, coroutine: Coroutine) -> None:
        asyncio.run_coroutine_threadsafe(self._guard(coroutine), self._loop)

    # Everything below runs in the printer thread

    async def _guard(self, coroutine: Coroutine) -> None:
        task = asyncio.current_task()
        self._tasks.add(task)
        try:
            await self._run_guarded(coroutine)
        finally:
            coroutine.close()  # Without effect unless it was cancelled before it started
            self._tasks.discard(task)

    async def _run_guarded(self, coroutine: Coroutine) -> None:
        async with self._lock:
            try:
                await coroutine
            except DeviceNotFound:
                name = MODELS[self.model].name if self.model in MODELS else "printer"
                await self._drop()
                self.failed.emit(
                    f"No {name} found. Turn it on, keep it close, and close the Niimbot app on your phone."
                )
            except (BLEException, PrinterException) as e:
                self._after_failure()
                self.failed.emit(str(e))
            except Exception as e:
                logger.exception("Printer operation failed")
                await self._drop()
                self.failed.emit(f"Unexpected printer problem: {e}")

    def _after_failure(self) -> None:
        connected = self._client is not None and self._client.transport.is_connected
        if not connected:
            self._client = None
        self._set_state(CONNECTED if connected else DISCONNECTED)

    def _set_state(self, state: str) -> None:
        if state != self.state:
            self.state = state
            self.state_changed.emit(state)

    async def _connect(self, model: str) -> None:
        if self._client and self.model == model and self._client.transport.is_connected:
            self._set_state(CONNECTED)
            return
        await self._drop()
        self.model = model
        self._set_state(CONNECTING)
        client = PrinterClient(await find_device(model))
        await client.connect()
        self._client = client
        self._set_state(CONNECTED)
        self._heartbeat = asyncio.create_task(self._watch(client))

    async def _disconnect(self) -> None:
        await self._drop()

    async def _drop(self) -> None:
        if self._heartbeat and self._heartbeat is not asyncio.current_task():
            self._heartbeat.cancel()
        self._heartbeat = None
        client, self._client = self._client, None
        if client:
            try:
                await client.disconnect()
            except Exception as e:  # The link may already be gone
                logger.debug(f"Disconnect failed: {e!r}")
        self.battery_changed.emit(None)
        self._set_state(DISCONNECTED)

    async def _print(self, model: str, pages: list[Image.Image], copies: int, density: int, tag: object) -> None:
        await self._connect(model)
        self._set_state(PRINTING)
        for page in pages:
            await self._client.print_image(page, density=min(density, MODELS[model].max_density), quantity=copies)
        self._set_state(CONNECTED)
        self.printed.emit(tag)

    async def _watch(self, client: PrinterClient) -> None:
        """Read the battery level and notice when the printer goes away."""
        while client is self._client:
            async with self._lock:
                if client is not self._client:
                    return
                if not client.transport.is_connected:  # A heartbeat would try to reconnect
                    await self._drop()
                    return
                try:
                    power = (await client.heartbeat())["power_level"]
                    # Some printers report 0 to 4 bars, others a percentage
                    self.battery_changed.emit(power * 25 if power is not None and power <= 4 else power)
                except (BLEException, PrinterException) as e:
                    logger.debug(f"Heartbeat failed: {e}")
            await asyncio.sleep(self.HEARTBEAT_SECONDS)

    async def _shut_down(self) -> None:
        # Do not wait for a scan, a connection attempt or a slow answer
        tasks = [task for task in (*self._tasks, self._heartbeat) if task]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await self._drop()
