"""Write the Windows version resource that PyInstaller embeds in YTDownloader.exe.

    python packaging/make_version_info.py <version> <output file>

The result is what Explorer shows under Properties > Details. build.ps1 calls
this with the version from ytdownloader.__version__, so the number has one source.
"""

import sys
from pathlib import Path

TEMPLATE = """\
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers={numbers},
    prodvers={numbers},
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable('040904B0', [
        StringStruct('CompanyName', 'yuuu0811'),
        StringStruct('FileDescription', 'YT Downloader'),
        StringStruct('FileVersion', '{version}'),
        StringStruct('InternalName', 'YTDownloader'),
        StringStruct('LegalCopyright', 'Copyright (c) 2026 yuuu0811. MIT License.'),
        StringStruct('OriginalFilename', 'YTDownloader.exe'),
        StringStruct('ProductName', 'YT Downloader'),
        StringStruct('ProductVersion', '{version}')
      ])
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""


def main(version: str, output: str) -> None:
    parts = [int(p) for p in version.split(".")]
    if not 1 <= len(parts) <= 4:
        raise SystemExit(f"cannot turn {version!r} into a Windows version number")
    numbers = tuple(parts + [0] * (4 - len(parts)))
    Path(output).write_text(TEMPLATE.format(numbers=numbers, version=version), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
