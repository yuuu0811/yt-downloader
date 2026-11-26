"""Background threads. Everything slow (network, yt-dlp) runs here, never on the UI thread."""

from __future__ import annotations

import threading
import urllib.request
from urllib.parse import urlsplit

from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QImage

from ..core import updater
from ..core.formats import DownloadRequest
from ..core.ytdlp import DownloadJob, InfoJob, YtdlpError, core_version


class InfoWorker(QThread):
    succeeded = Signal(str, object)         # url, VideoInfo
    failed = Signal(str, str, str)          # url, code, text

    def __init__(self, url: str, parent=None):
        super().__init__(parent)
        self.url = url
        self._job = InfoJob(url)

    def cancel(self) -> None:
        self._job.cancel()

    def run(self) -> None:
        try:
            info = self._job.run()
        except YtdlpError as exc:
            self.failed.emit(self.url, exc.code, exc.text)
        except Exception as exc:  # noqa: BLE001 - a worker must never die silently
            self.failed.emit(self.url, "unknown", str(exc))
        else:
            self.succeeded.emit(self.url, info)


class ThumbnailWorker(QThread):
    """Fetches a video's picture, trying each candidate URL until one yields a real image."""

    loaded = Signal(str, bytes)             # video id, image bytes

    MAX_BYTES = 2 * 1024 * 1024
    MIN_WIDTH = 200                         # the "no such picture" placeholder is 120 px wide

    def __init__(self, video_id: str, urls: tuple[str, ...], parent=None):
        super().__init__(parent)
        self.video_id = video_id
        self.urls = tuple(urls)

    @classmethod
    def fetch(cls, url: str) -> bytes | None:
        """Bytes of a usable picture at ``url``, or None (missing, too big, not an image)."""
        parts = urlsplit(url)
        if parts.scheme != "https" or (parts.hostname or "").lower() != "i.ytimg.com":
            return None
        try:
            request = urllib.request.Request(url, headers={"User-Agent": updater.USER_AGENT})
            with urllib.request.urlopen(request, timeout=15) as response:
                data = response.read(cls.MAX_BYTES + 1)
        except (OSError, ValueError):
            return None                     # includes the 404 a missing size answers with
        if not 0 < len(data) <= cls.MAX_BYTES:
            return None
        image = QImage()
        if not image.loadFromData(data) or image.width() < cls.MIN_WIDTH:
            return None
        return data

    def run(self) -> None:
        for url in self.urls:
            data = self.fetch(url)
            if data is not None:
                self.loaded.emit(self.video_id, data)
                return


class DownloadWorker(QThread):
    progressed = Signal(object)             # ProgressState
    completed = Signal(object)              # DownloadResult

    def __init__(self, request: DownloadRequest, parent=None):
        super().__init__(parent)
        self._job = DownloadJob(request, on_progress=self.progressed.emit)

    def cancel(self) -> None:
        self._job.cancel()

    def run(self) -> None:
        from ..core.ytdlp import DownloadResult
        try:
            result = self._job.run()
        except Exception as exc:  # noqa: BLE001
            result = DownloadResult("error", error_code="unknown", error_text=str(exc))
        self.completed.emit(result)


class CoreVersionWorker(QThread):
    resolved = Signal(str)                  # version, or "" when it cannot be read

    def run(self) -> None:
        try:
            self.resolved.emit(core_version())
        except Exception:  # noqa: BLE001
            self.resolved.emit("")


class CoreUpdateCheckWorker(QThread):
    """Looks up the latest yt-dlp. Reports whenever the answer is known, newer or not;

    stays silent when it cannot be determined, so "never found out" and
    "confirmed up to date" remain different things to the window.
    """

    checked = Signal(str, str)              # installed version, latest version

    def run(self) -> None:
        try:
            info = updater.check_core_update()
        except Exception:  # noqa: BLE001
            return
        if info is not None:
            self.checked.emit(info.current, info.latest)


class CoreUpdateWorker(QThread):
    progressed = Signal(float)
    succeeded = Signal(object)              # UpdateResult
    failed = Signal(str)                    # error code

    def __init__(self, parent=None):
        super().__init__(parent)
        self._cancelled = threading.Event()

    def cancel(self) -> None:
        """Abandon the update if the old executable has not been replaced yet."""
        self._cancelled.set()

    def run(self) -> None:
        try:
            result = updater.update_core(self.progressed.emit, self._cancelled.is_set)
        except updater.UpdateError as exc:
            self.failed.emit(exc.code)
        except Exception:  # noqa: BLE001
            self.failed.emit("invalid")
        else:
            self.succeeded.emit(result)


class AppUpdateWorker(QThread):
    found = Signal(str, str)                # tag, release page URL

    def __init__(self, current_version: str, repo: str, parent=None):
        super().__init__(parent)
        self._current = current_version
        self._repo = repo

    def run(self) -> None:
        release = updater.check_app_update(self._current, self._repo)
        if release is not None and release.html_url.startswith("https://github.com/"):
            self.found.emit(release.tag, release.html_url)
