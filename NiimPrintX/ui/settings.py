"""Everything the program remembers between runs."""

import json
from dataclasses import dataclass, field, fields
from pathlib import Path

from PySide6.QtCore import QByteArray, QSettings, QStandardPaths

from NiimPrintX.nimmy.models import MODELS

THEMES = ("system", "light", "dark")


@dataclass
class Settings:
    theme: str = "system"
    auto_connect: bool = True
    last_connected: str = ""  # Model of the last successful connection
    reopen_last: bool = True
    show_recent: bool = True
    printer: str = "d11"
    size: list = field(default_factory=lambda: [40, 12])
    font: str = "Arial"
    margin: float = 1.5
    density: int = 3
    offsets: dict = field(default_factory=dict)  # Model name to [along, across] in mm
    geometry: str = ""

    def offset(self, printer: str) -> tuple[float, float]:
        along, across = self.offsets.get(printer, (0.0, 0.0))
        return along, across

    @classmethod
    def load(cls) -> "Settings":
        store = _store()
        settings = cls()
        for entry in fields(cls):
            default = getattr(settings, entry.name)
            try:
                value = json.loads(str(store.value(entry.name)))
            except ValueError:
                continue
            number = isinstance(default, (int, float)) and not isinstance(default, bool)
            if number and isinstance(value, (int, float)) and not isinstance(value, bool):
                setattr(settings, entry.name, type(default)(value))
            elif type(value) is type(default):
                setattr(settings, entry.name, value)
        settings._repair()
        return settings

    def save(self) -> None:
        store = _store()
        for entry in fields(self):
            store.setValue(entry.name, json.dumps(getattr(self, entry.name)))

    def _repair(self) -> None:
        """Replace values that a damaged or hand-edited file could contain."""
        defaults = Settings()
        if self.theme not in THEMES:
            self.theme = defaults.theme
        if self.printer not in MODELS or not MODELS[self.printer].sizes:
            self.printer = defaults.printer
        if tuple(self.size) not in MODELS[self.printer].sizes:
            self.size = list(MODELS[self.printer].sizes[0])
        self.margin = min(max(self.margin, 0.0), 5.0)
        self.density = min(max(self.density, 1), 5)
        self.offsets = {
            model: value
            for model, value in self.offsets.items()
            if isinstance(value, list) and len(value) == 2 and all(isinstance(v, (int, float)) for v in value)
        }

    @property
    def geometry_bytes(self) -> QByteArray:
        return QByteArray.fromBase64(self.geometry.encode("ascii", "ignore"))


def _store() -> QSettings:
    return QSettings(QSettings.Format.IniFormat, QSettings.Scope.UserScope, "NiimPrintX", "NiimPrintX")


def data_folder() -> Path:
    """Folder for the last session and the recently printed labels."""
    base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation)
    folder = Path(base) / "NiimPrintX"
    folder.mkdir(parents=True, exist_ok=True)
    return folder
