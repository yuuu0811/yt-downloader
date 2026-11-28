# PyInstaller spec. Build with scripts\build.ps1 rather than calling this directly.
#
# Produces a one-folder app:  dist\YTDownloader\YTDownloader.exe  +  _internal\
# The third-party tools (bin\) are copied in afterwards by build.ps1; they are
# deliberately not part of the frozen bundle so yt-dlp can be replaced on its own.

from pathlib import Path

ROOT = Path(SPECPATH).resolve().parent
ICON = ROOT / "packaging" / "YTDownloader.ico"      # one file: the exe icon and, at run time, the window icon
# Written by build.ps1 (packaging/make_version_info.py) just before PyInstaller runs.
VERSION_INFO = ROOT / "build" / "version_info.txt"

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT / "src")],          # main.py adds src at run time; the analysis needs it too
    datas=[
        (str(ROOT / "src" / "ytdownloader" / "assets"), "ytdownloader/assets"),
        (str(ICON), "ytdownloader/assets"),
    ],
    hiddenimports=[],
    excludes=["tkinter", "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtTest"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="YTDownloader",
    console=False,                       # windowed app: no console flashes up
    icon=str(ICON),
    version=str(VERSION_INFO) if VERSION_INFO.exists() else None,
    upx=False,                          # UPX-packed executables draw more antivirus false positives
)

coll = COLLECT(exe, a.binaries, a.datas, name="YTDownloader", upx=False)
