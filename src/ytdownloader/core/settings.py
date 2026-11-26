"""User settings, stored as JSON under %APPDATA% so replacing the app folder keeps them."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from . import paths

KINDS = ("video", "audio")
VIDEO_MODES = ("compat", "best")
AUDIO_FORMATS = ("mp3", "m4a", "opus")
MP3_BITRATES = (320, 256, 192, 128)
THEMES = ("", "light", "dark")          # "" = follow the system
LANGUAGES = ("", "zh_TW", "en")         # "" = follow the system


@dataclass
class Settings:
    output_dir: str = ""
    kind: str = "video"
    video_mode: str = "compat"
    video_height: int = 0               # 0 = best available
    audio_format: str = "mp3"
    mp3_bitrate: int = 192
    theme: str = ""
    language: str = ""
    check_app_update: bool = True
    check_core_update: bool = True      # look for a newer yt-dlp at start-up (no switch in the UI yet)

    def normalise(self) -> "Settings":
        """Replace anything invalid with its default so a hand-edited file cannot break the app."""
        default = Settings()
        if not isinstance(self.output_dir, str):
            self.output_dir = default.output_dir
        if self.kind not in KINDS:
            self.kind = default.kind
        if self.video_mode not in VIDEO_MODES:
            self.video_mode = default.video_mode
        if not isinstance(self.video_height, int) or isinstance(self.video_height, bool) or self.video_height < 0:
            self.video_height = default.video_height
        if self.audio_format not in AUDIO_FORMATS:
            self.audio_format = default.audio_format
        if self.mp3_bitrate not in MP3_BITRATES:
            self.mp3_bitrate = default.mp3_bitrate
        if self.theme not in THEMES:
            self.theme = default.theme
        if self.language not in LANGUAGES:
            self.language = default.language
        if not isinstance(self.check_app_update, bool):
            self.check_app_update = default.check_app_update
        if not isinstance(self.check_core_update, bool):
            self.check_core_update = default.check_core_update
        return self


def settings_path() -> Path:
    return paths.config_dir() / "settings.json"


def load(path: Path | None = None) -> Settings:
    path = path or settings_path()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Settings()
    if not isinstance(raw, dict):
        return Settings()
    known = {f.name for f in fields(Settings)}
    return Settings(**{k: v for k, v in raw.items() if k in known}).normalise()


def save(settings: Settings, path: Path | None = None) -> None:
    path = path or settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(asdict(settings), ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)
