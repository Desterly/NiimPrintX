import re
import sys
from pathlib import Path

from loguru import logger
from PySide6.QtCore import QLoggingCategory
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from NiimPrintX.nimmy.logger_config import setup_logger
from NiimPrintX.ui.icon_picker import ICON_FOLDER
from NiimPrintX.ui.main_window import MainWindow
from NiimPrintX.ui.printer_service import PrinterService
from NiimPrintX.ui.settings import Settings


def main() -> int:
    verbosity = sum(argument.count("v") for argument in sys.argv[1:] if re.fullmatch("-v+", argument))
    if sys.stderr is None:  # Packaged without a console
        logger.remove()
    else:
        setup_logger(verbosity)
    # Qt reads the color profile of the screen at startup and complains about harmless flaws in it
    QLoggingCategory.setFilterRules("qt.gui.icc.warning=false")
    app = QApplication(sys.argv)
    app.setApplicationName("NiimPrintX")
    app.setDesktopFileName("io.github.labbots.NiimPrintX")
    app.setStyle("Fusion")
    app.setWindowIcon(QIcon(str(ICON_FOLDER.parent / "assets" / "icon.ico")))

    window = MainWindow(Settings.load(), PrinterService())
    files = [argument for argument in app.arguments()[1:] if not argument.startswith("-")]
    if files:
        window.load(Path(files[0]))
    else:
        window.restore_session()
    window.show()
    window.connect_last_printer()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
