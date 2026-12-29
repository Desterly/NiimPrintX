# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path

root = Path(SPECPATH).parent.parent
ui = root / "NiimPrintX" / "ui"

a = Analysis(
    [str(ui / "__main__.py")],
    pathex=[str(root)],
    datas=[
        (str(ui / "icons"), "NiimPrintX/ui/icons"),
        (str(ui / "assets"), "NiimPrintX/ui/assets"),
    ],
    excludes=["tkinter"],
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    exclude_binaries=True,
    name="NiimPrintX",
    console=False,
    upx=False,  # UPX breaks Qt libraries
    icon=str(ui / "assets" / "icon.icns"),
)
coll = COLLECT(exe, a.binaries, a.datas, upx=False, name="NiimPrintX")
app = BUNDLE(
    coll,
    name="NiimPrintX.app",
    icon=str(ui / "assets" / "icon.icns"),
    bundle_identifier="io.github.labbots.NiimPrintX",
    info_plist={
        "LSMinimumSystemVersion": "14.0",  # Required by Qt
        # macOS ends programs that use Bluetooth without saying why
        "NSBluetoothAlwaysUsageDescription": "NiimPrintX uses Bluetooth to print on your label printer.",
    },
)
