"""Where things live. The single place that knows about dev vs. packaged layout.

External tools are always resolved to an explicit file under ``<app root>/bin``.
There is deliberately no fallback to the system PATH: a machine that happens to
have ffmpeg or yt-dlp installed would otherwise hide a broken bundle.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from .. import APP_ID

TOOLS = ("yt-dlp", "deno", "ffmpeg", "ffprobe")


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def app_root() -> Path:
    """Folder that holds the exe (packaged) or the repository root (dev)."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    # src/ytdownloader/core/paths.py -> repository root
    return Path(__file__).resolve().parents[3]


def bin_dir() -> Path:
    return app_root() / "bin"


def tool(name: str) -> Path:
    if name not in TOOLS:
        raise ValueError(f"unknown tool: {name}")
    return bin_dir() / f"{name}.exe"


def missing_tools() -> list[str]:
    return [name for name in TOOLS if not tool(name).is_file()]


def assets_dir() -> Path:
    return Path(__file__).resolve().parents[1] / "assets"


ICON_NAME = "YTDownloader.ico"


def icon_path() -> Path:
    """The application icon. One file serves the exe and the window.

    It lives in packaging/ in the repository; a build copies it next to the
    other assets inside the bundle.
    """
    if is_frozen():
        return assets_dir() / ICON_NAME
    return app_root() / "packaging" / ICON_NAME


def config_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    return Path(base) / APP_ID


def system_exe(name: str) -> str:
    """Absolute path to a Windows system executable (taskkill, explorer)."""
    root = os.environ.get("SystemRoot", r"C:\Windows")
    candidates = [Path(root) / "System32" / name, Path(root) / name]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return name
