"""URL checks, video metadata, and the yt-dlp format selectors behind each UI choice."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlsplit

from .settings import AUDIO_FORMATS, KINDS, MP3_BITRATES, VIDEO_MODES

YOUTUBE_HOSTS = frozenset({
    "youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com",
    "youtu.be", "www.youtube-nocookie.com",
})

_VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")


_VIDEO_PATH_PREFIXES = ("/shorts/", "/live/", "/embed/", "/v/")


def classify_url(text: str) -> str:
    """Say what a piece of text points at: "video", "playlist" or "invalid".

    Only http(s) URLs on YouTube hosts count, which also guarantees an accepted
    value can never be mistaken for a command-line option. A watch URL that
    also carries a ``list=`` parameter is a video; only the video is fetched.
    """
    url = (text or "").strip()
    if not url or any(ch.isspace() for ch in url):
        return "invalid"
    if not re.match(r"^https?://", url, re.IGNORECASE):
        return "invalid"
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        query = parse_qs(parts.query)
    except ValueError:
        return "invalid"
    if host not in YOUTUBE_HOSTS:
        return "invalid"

    path = parts.path or "/"
    if host == "youtu.be":
        return "video" if _VIDEO_ID.match(path.strip("/")) else "invalid"
    if path.rstrip("/") == "/watch":
        return "video" if query.get("v", [""])[0] else "invalid"
    if any(path.startswith(prefix) and len(path) > len(prefix) for prefix in _VIDEO_PATH_PREFIXES):
        return "video"
    if path.rstrip("/") == "/playlist" and query.get("list", [""])[0]:
        return "playlist"
    return "invalid"


def normalise_url(text: str) -> str | None:
    """Return a clean single-video YouTube URL, or None when the text is not one."""
    return text.strip() if classify_url(text) == "video" else None


@dataclass(frozen=True)
class VideoInfo:
    video_id: str
    title: str
    uploader: str
    duration: int | None            # seconds
    heights_compat: tuple[int, ...]  # H.264 only, descending
    heights_best: tuple[int, ...]    # any codec, descending

    @property
    def thumbnail_url(self) -> str | None:
        """The small 16:9 picture, which exists for every video."""
        if _VIDEO_ID.match(self.video_id):
            return f"https://i.ytimg.com/vi/{self.video_id}/mqdefault.jpg"
        return None

    @property
    def thumbnail_urls(self) -> tuple[str, ...]:
        """Pictures to try, largest first. The big ones do not exist for every video,
        so the small one that always does comes last as the fallback. All are 16:9 JPEG."""
        if not _VIDEO_ID.match(self.video_id):
            return ()
        base = f"https://i.ytimg.com/vi/{self.video_id}"
        return (f"{base}/maxresdefault.jpg", f"{base}/hq720.jpg", f"{base}/mqdefault.jpg")

    def heights(self, mode: str) -> tuple[int, ...]:
        return self.heights_compat if mode == "compat" else self.heights_best


class InfoError(Exception):
    """The metadata describes something this version does not download."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def parse_info(data: dict) -> VideoInfo:
    """Build a VideoInfo from ``yt-dlp -J`` output.

    The quality lists come from the format dictionaries, never from the
    human-readable ``-F`` table.
    """
    if not isinstance(data, dict):
        raise InfoError("unknown")
    if data.get("_type") == "playlist" or "entries" in data:
        raise InfoError("playlist")
    if data.get("is_live") or data.get("live_status") in ("is_live", "is_upcoming"):
        raise InfoError("live")

    compat: set[int] = set()
    best: set[int] = set()
    for fmt in data.get("formats") or []:
        if not isinstance(fmt, dict):
            continue
        vcodec = fmt.get("vcodec") or "none"
        height = fmt.get("height")
        if vcodec == "none" or not isinstance(height, int) or height <= 0:
            continue
        best.add(height)
        if vcodec.startswith("avc1") or vcodec.startswith("h264"):
            compat.add(height)

    duration = data.get("duration")
    return VideoInfo(
        video_id=str(data.get("id") or ""),
        title=str(data.get("title") or ""),
        uploader=str(data.get("uploader") or data.get("channel") or ""),
        duration=int(duration) if isinstance(duration, (int, float)) else None,
        heights_compat=tuple(sorted(compat, reverse=True)),
        heights_best=tuple(sorted(best, reverse=True)),
    )


@dataclass
class DownloadRequest:
    url: str
    output_dir: str
    kind: str = "video"             # "video" | "audio"
    video_mode: str = "compat"      # "compat" (H.264) | "best" (any codec)
    video_height: int = 0           # 0 = best available
    audio_format: str = "mp3"       # "mp3" | "m4a" | "opus"
    mp3_bitrate: int = 192
    extra_args: list[str] = field(default_factory=list)

    def validate(self) -> None:
        if normalise_url(self.url) is None:
            raise ValueError("url")
        if self.kind not in KINDS:
            raise ValueError("kind")
        if self.video_mode not in VIDEO_MODES:
            raise ValueError("video_mode")
        if not isinstance(self.video_height, int) or self.video_height < 0:
            raise ValueError("video_height")
        if self.audio_format not in AUDIO_FORMATS:
            raise ValueError("audio_format")
        if self.mp3_bitrate not in MP3_BITRATES:
            raise ValueError("mp3_bitrate")


def format_args(request: DownloadRequest) -> list[str]:
    """yt-dlp arguments that select and post-process formats for this request.

    Selectors use explicit ``bv`` (video-only) + ``ba`` pairs with a height cap.
    ``bv*`` is avoided on purpose: it happily picks a low-resolution pre-merged
    file over a better video-only stream.
    """
    request.validate()
    if request.kind == "audio":
        if request.audio_format == "mp3":
            return ["-f", "ba/b", "-x", "--audio-format", "mp3",
                    "--audio-quality", f"{request.mp3_bitrate}K", "--embed-metadata"]
        if request.audio_format == "m4a":
            # AAC source is copied into .m4a without re-encoding.
            return ["-f", "ba[acodec^=mp4a]/ba/b", "-x", "--audio-format", "m4a", "--embed-metadata"]
        return ["-f", "ba[acodec=opus]/ba/b", "-x", "--audio-format", "opus", "--embed-metadata"]

    cap = f"[height<={request.video_height}]" if request.video_height else ""
    if request.video_mode == "compat":
        selector = (
            f"bv{cap}[vcodec^=avc1]+ba[acodec^=mp4a]"
            f"/bv{cap}[vcodec^=avc1]+ba"
            f"/b{cap}[vcodec^=avc1]"
            f"/b{cap}/b"
        )
    else:
        selector = f"bv{cap}+ba[acodec^=mp4a]/bv{cap}+ba/b{cap}/b"
    return ["-f", selector, "--merge-output-format", "mp4"]


def format_duration(seconds: int | None) -> str:
    if seconds is None or seconds < 0:
        return ""
    hours, rest = divmod(int(seconds), 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"
