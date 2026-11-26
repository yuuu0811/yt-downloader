"""Updating the bundled yt-dlp, and checking whether this app has a newer release.

yt-dlp's own ``-U`` is not used. Its 2026.10.21 release notes say that old
yt-dlp executables are vulnerable to man-in-the-middle attacks, recommend
avoiding the self-updater where that is a concern, and point to a certifi
security advisory (GHSA-6q48-6c7w-9gw2) for details. That advisory has not been
read for this project, so the exact cause is not asserted here.

What is known: this app does the download itself through Python's ``ssl``
default context, which on Windows trusts the operating system's certificate
store and does not use certifi. Concluding that this sidesteps the problem the
notes describe is an inference from the notes naming certifi, not a verified
fact.

What the SHA-256 check does and does not prove: the checksum file is fetched
from the same GitHub release as the executable, so a match shows the file
arrived intact. It is not an independent proof of who published it; that rests
on the TLS connection to github.com.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

from . import paths
from .ytdlp import YtdlpError, core_version, exe_version

YTDLP_REPO = "yt-dlp/yt-dlp"
YTDLP_ASSET = "yt-dlp.exe"
YTDLP_SUMS = "SHA2-256SUMS"
USER_AGENT = "YTDownloader"
MAX_EXE_BYTES = 200 * 1024 * 1024
MAX_TEXT_BYTES = 2 * 1024 * 1024

_ALLOWED_HOST_SUFFIXES = ("github.com", "githubusercontent.com")


class UpdateError(Exception):
    def __init__(self, code: str, text: str = ""):
        super().__init__(f"{code}: {text}" if text else code)
        self.code = code            # network | rate_limited | checksum | invalid | permission
        self.text = text


@dataclass(frozen=True)
class Release:
    tag: str
    html_url: str
    assets: dict[str, str]          # file name -> download URL


@dataclass(frozen=True)
class UpdateResult:
    status: str                     # updated | current
    old_version: str
    new_version: str


def _check_url(url: str) -> None:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    allowed = any(host == s or host.endswith("." + s) for s in _ALLOWED_HOST_SUFFIXES)
    if parts.scheme != "https" or not allowed:
        raise UpdateError("invalid", f"refusing to fetch {url}")


class _SafeRedirects(urllib.request.HTTPRedirectHandler):
    """Follow redirects only to https URLs on GitHub's own hosts."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(url: str, timeout: float):
    _check_url(url)
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT, "Accept": "application/vnd.github+json, application/octet-stream"})
    opener = urllib.request.build_opener(_SafeRedirects)
    try:
        return opener.open(request, timeout=timeout)
    except urllib.error.HTTPError as exc:
        if exc.code in (403, 429):
            raise UpdateError("rate_limited", str(exc)) from exc
        raise UpdateError("network", str(exc)) from exc
    except (urllib.error.URLError, OSError) as exc:
        raise UpdateError("network", str(exc)) from exc


@dataclass(frozen=True)
class CoreUpdateInfo:
    current: str
    latest: str

    @property
    def available(self) -> bool:
        return is_newer(self.latest, self.current)


def check_core_update(timeout: float = 8.0) -> CoreUpdateInfo | None:
    """Compare the bundled yt-dlp with the latest release, without changing anything.

    Returns None when either side cannot be determined; a background check at
    start-up must never raise or get in the user's way. The short timeout keeps
    a stalled connection from delaying the app's exit.
    """
    try:
        current = core_version()
        release = latest_release(YTDLP_REPO, timeout=timeout)
    except (YtdlpError, UpdateError):
        return None
    return CoreUpdateInfo(current=current, latest=release.tag)


def _http_get_bytes(url: str, timeout: float = 30.0) -> bytes:
    with _open(url, timeout) as response:
        data = response.read(MAX_TEXT_BYTES + 1)
    if len(data) > MAX_TEXT_BYTES:
        raise UpdateError("invalid", "response too large")
    return data


def _http_download(url: str, dest: Path, on_progress: Callable[[float], None] | None = None,
                   timeout: float = 60.0, should_cancel: Callable[[], bool] | None = None) -> str:
    """Stream ``url`` to ``dest`` and return the SHA-256 of what was written."""
    digest = hashlib.sha256()
    try:
        with _open(url, timeout) as response, open(dest, "wb") as handle:
            total = int(response.headers.get("Content-Length") or 0)
            written = 0
            while True:
                if should_cancel is not None and should_cancel():
                    raise UpdateError("cancelled")
                chunk = response.read(256 * 1024)
                if not chunk:
                    break
                written += len(chunk)
                if written > MAX_EXE_BYTES:
                    raise UpdateError("invalid", "download too large")
                handle.write(chunk)
                digest.update(chunk)
                if on_progress and total:
                    on_progress(min(written / total, 1.0))
    except PermissionError as exc:
        raise UpdateError("permission", str(exc)) from exc
    except UpdateError:
        raise
    except OSError as exc:
        raise UpdateError("network", str(exc)) from exc
    return digest.hexdigest()


def latest_release(repo: str, timeout: float = 30.0) -> Release:
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo or ""):
        raise UpdateError("invalid", "bad repository name")
    raw = _http_get_bytes(f"https://api.github.com/repos/{repo}/releases/latest", timeout)
    try:
        data = json.loads(raw.decode("utf-8"))
        assets = {a["name"]: a["browser_download_url"] for a in data.get("assets", [])}
        return Release(tag=str(data["tag_name"]), html_url=str(data.get("html_url", "")), assets=assets)
    except (ValueError, KeyError, TypeError) as exc:
        raise UpdateError("invalid", "unexpected release data") from exc


def parse_version(text: str) -> tuple[int, ...]:
    """'2026.11.23' -> (2026, 11, 23); 'v1.2.0' -> (1, 2, 0). Non-numeric input -> ()."""
    return tuple(int(n) for n in re.findall(r"\d+", (text or "").split("+")[0]))


def is_newer(candidate: str, current: str) -> bool:
    new, old = parse_version(candidate), parse_version(current)
    return bool(new) and new > old


def parse_checksums(text: str, filename: str) -> str:
    """Find ``filename`` in a ``<hex>  <name>`` listing and return its lowercase digest."""
    for line in text.splitlines():
        fields = line.split()
        if len(fields) == 2 and fields[1].lstrip("*") == filename and re.fullmatch(r"[0-9a-fA-F]{64}", fields[0]):
            return fields[0].lower()
    raise UpdateError("invalid", f"no checksum listed for {filename}")


def update_core(on_progress: Callable[[float], None] | None = None,
                should_cancel: Callable[[], bool] | None = None) -> UpdateResult:
    """Replace bin/yt-dlp.exe with the latest official release if it is newer.

    The new file is downloaded beside the old one, verified, and executed once
    before it takes the old one's place. The old executable is kept as a backup
    until the replacement has been run successfully, and restored otherwise.

    ``should_cancel`` is polled while downloading and once more just before the
    swap. Cancelling raises UpdateError("cancelled") and leaves the existing
    executable exactly as it was; once the swap has begun it runs to completion.
    """
    target = paths.tool("yt-dlp")
    try:
        current = core_version()
    except YtdlpError:
        current = ""                # missing or broken: an update is exactly what is needed

    release = latest_release(YTDLP_REPO)
    if current and not is_newer(release.tag, current):
        return UpdateResult("current", current, current)
    if YTDLP_ASSET not in release.assets or YTDLP_SUMS not in release.assets:
        raise UpdateError("invalid", "release is missing expected files")

    expected = parse_checksums(_http_get_bytes(release.assets[YTDLP_SUMS]).decode("utf-8", "replace"), YTDLP_ASSET)

    fresh = target.with_name(target.name + ".new")
    backup = target.with_name(target.name + ".bak")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        actual = _http_download(release.assets[YTDLP_ASSET], fresh, on_progress, should_cancel=should_cancel)
        if actual != expected:
            raise UpdateError("checksum", f"expected {expected}, got {actual}")
        try:
            new_version = exe_version(fresh)
        except YtdlpError as exc:
            raise UpdateError("invalid", f"downloaded file does not run: {exc.text}") from exc
        if should_cancel is not None and should_cancel():
            raise UpdateError("cancelled")

        try:
            if target.exists():
                os.replace(target, backup)
            os.replace(fresh, target)
        except OSError as exc:
            if backup.exists() and not target.exists():
                os.replace(backup, target)
            raise UpdateError("permission", str(exc)) from exc

        try:
            exe_version(target)
        except YtdlpError as exc:
            if backup.exists():
                os.replace(backup, target)
            raise UpdateError("invalid", f"updated file does not run: {exc.text}") from exc
        _unlink(backup)
        return UpdateResult("updated", current, new_version)
    finally:
        _unlink(fresh)


def _unlink(path: Path) -> None:
    try:
        path.unlink()
    except OSError:
        pass


def check_app_update(current_version: str, repo: str) -> Release | None:
    """Return the newer release of this app, or None. Never raises for network trouble."""
    if not repo:
        return None
    try:
        release = latest_release(repo)
    except UpdateError:
        return None
    return release if is_newer(release.tag, current_version) else None
