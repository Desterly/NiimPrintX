# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path

root = Path(SPECPATH).parent.parent

a = Analysis(
    [str(root / "NiimPrintX" / "cli" / "__main__.py")],
    pathex=[str(root)],
    excludes=["tkinter", "PySide6"],
)
pyz = PYZ(a.pure)

exe = EXE(pyz, a.scripts, exclude_binaries=True, name="niimprintx", console=True, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, upx=False, name="niimprintx")
