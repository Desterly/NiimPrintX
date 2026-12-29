"""What the program knows about each printer model."""

from dataclasses import dataclass

MM_PER_INCH = 25.4

_NARROW_SIZES = ((40, 12), (30, 14), (50, 14), (75, 12), (109, 12.5))


@dataclass(frozen=True)
class PrinterModel:
    name: str
    dpi: int
    head_px: int  # Widest image the print head can print
    max_density: int
    sizes: tuple[tuple[float, float], ...] = ()  # Label length and width in mm, for the GUI

    def dots(self, mm: float) -> int:
        return round(mm / MM_PER_INCH * self.dpi)


MODELS = {
    "b1": PrinterModel("B1", 203, 384, 5),
    "b18": PrinterModel("B18", 203, 384, 3, ((40, 14), (50, 14), (120, 14))),
    "b21": PrinterModel("B21", 203, 384, 5),
    "d11": PrinterModel("D11", 203, 96, 3, _NARROW_SIZES),
    "d11_h": PrinterModel("D11_H", 300, 144, 3, _NARROW_SIZES),
    "d101": PrinterModel("D101", 203, 240, 3, _NARROW_SIZES),
    "d110": PrinterModel("D110", 203, 96, 3, ((30, 15), (40, 12), (50, 14), (75, 12), (109, 12.5))),
}
