import sys
from pathlib import Path

from loguru import logger
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from NiimPrintX.ui.icon_picker import ICON_FOLDER
from NiimPrintX.ui.main_window import MainWindow
from NiimPrintX.ui.printer_service import PrinterService
from NiimPrintX.ui.settings import Settings


def main() -> int:
    if sys.stderr is None:  # Packaged without a console
        logger.remove()
    app = QApplication(sys.argv)
    app.setApplicationName("NiimPrintX")
    app.setDesktopFileName("io.github.labbots.NiimPrintX")
    app.setStyle("Fusion")
    app.setWindowIcon(QIcon(str(ICON_FOLDER.parent / "assets" / "icon.ico")))

    window = MainWindow(Settings.load(), PrinterService())
    files = app.arguments()[1:]
    if files:
        window.load(Path(files[0]))
    else:
        window.restore_session()
    window.show()
    window.connect_last_printer()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
