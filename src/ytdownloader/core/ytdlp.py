"""Runs yt-dlp as a child process and turns its output into structured events.

Qt-free on purpose so it can be tested without a GUI.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import paths
from .formats import DownloadRequest, InfoError, VideoInfo, classify_url, format_args, parse_info

# Share of the progress bar given to downloading; the rest is post-processing.
DOWNLOAD_SHARE = 0.97

_DL = "@@DL|"
_PP = "@@PP|"
_PLAN = "@@PLAN|"
_FILE = "@@FILE|"

_PROGRESS_TEMPLATE = (
    "download:" + _DL
    + "%(progress.status)s|%(progress.downloaded_bytes)s|%(progress.total_bytes)s"
    "|%(progress.total_bytes_estimate)s|%(progress.speed)s|%(progress.eta)s"
    "|%(progress.fragment_index)s|%(progress.fragment_count)s"
)
_PP_TEMPLATE = "postprocess:" + _PP + "%(progress.status)s|%(progress.postprocessor)s"
_PLAN_TEMPLATE = (
    "before_dl:" + _PLAN
    + "%(requested_formats.:.filesize)j|%(requested_formats.:.filesize_approx)j"
)
_FILE_TEMPLATE = "after_move:" + _FILE + "%(filepath)s"

# (substring in yt-dlp's error text, error code). First match wins.
_ERROR_PATTERNS: tuple[tuple[str, str], ...] = (
    ("confirm you’re not a bot", "bot_check"),
    ("confirm you're not a bot", "bot_check"),
    ("confirm your age", "age_restricted"),
    ("age-restricted", "age_restricted"),
    ("members-only", "members_only"),
    ("join this channel", "members_only"),
    ("private video", "private"),
    ("video unavailable", "unavailable"),
    ("video is unavailable", "unavailable"),
    ("has been removed", "unavailable"),
    ("not available in your country", "geo_blocked"),
    ("premieres in", "not_yet"),
    ("will begin in", "not_yet"),
    # What a 2025.04.30 yt-dlp answered in November 2026 (observed, not guessed).
    ("the page needs to be reloaded", "extraction"),
    ("requested format is not available", "format_unavailable"),
    ("unsupported url", "bad_url"),
    ("is not a valid url", "bad_url"),
    ("http error 403", "forbidden"),
    ("http error 429", "rate_limited"),
    ("no space left", "disk_full"),
    ("errno 28", "disk_full"),
    ("permission denied", "permission"),
    ("winerror 5", "permission"),
    ("ffmpeg not found", "ffmpeg"),
    ("ffprobe and ffmpeg not found", "ffmpeg"),
    ("getaddrinfo failed", "network"),
    ("timed out", "network"),
    ("unable to download webpage", "network"),
    ("connection", "network"),
)


# Failures an out-of-date yt-dlp can cause, so a newer core is worth suggesting.
# "unknown" belongs here: an old core mostly fails in ways nobody has listed.
CORE_MAY_FIX = frozenset({"unknown", "extraction", "forbidden", "format_unavailable", "bot_check"})
# Of those, the ones that point at yt-dlp itself even when it is already the newest.
CORE_SIDE = frozenset({"extraction", "forbidden", "format_unavailable"})


def classify_error(text: str) -> str:
    lowered = (text or "").lower()
    for needle, code in _ERROR_PATTERNS:
        if needle in lowered:
            return code
    return "unknown"


class YtdlpError(Exception):
    def __init__(self, code: str, text: str = ""):
        super().__init__(f"{code}: {text}" if text else code)
        self.code = code
        self.text = text


def _base_args() -> list[str]:
    """Arguments shared by every yt-dlp call. Tools are passed by explicit path."""
    return [
        str(paths.tool("yt-dlp")),
        "--ignore-config",
        "--encoding", "utf-8",
        "--no-colors",
        "--no-playlist",
        "--js-runtimes", f"deno:{paths.tool('deno')}",
        "--ffmpeg-location", str(paths.bin_dir()),
    ]


def _child_env() -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return env


def _spawn(args: list[str], *, merge_stderr: bool) -> subprocess.Popen:
    return subprocess.Popen(
        args,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT if merge_stderr else subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=_child_env(),
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def kill_tree(proc: subprocess.Popen) -> None:
    """Terminate the process and everything it started (ffmpeg, deno)."""
    if proc.poll() is not None:
        return
    try:
        subprocess.run(
            [paths.system_exe("taskkill.exe"), "/PID", str(proc.pid), "/T", "/F"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=15, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        pass
    if proc.poll() is None:
        try:
            proc.kill()
        except OSError:
            pass


def _require_tools() -> None:
    missing = paths.missing_tools()
    if missing:
        raise YtdlpError("missing_tools", ", ".join(missing))


def core_version(timeout: float = 30.0) -> str:
    """Version string of the bundled yt-dlp."""
    if not paths.tool("yt-dlp").is_file():
        raise YtdlpError("missing_tools", "yt-dlp")
    return exe_version(paths.tool("yt-dlp"), timeout)


def exe_version(exe: Path, timeout: float = 30.0) -> str:
    try:
        done = subprocess.run(
            [str(exe), "--version"], stdin=subprocess.DEVNULL, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout, env=_child_env(),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise YtdlpError("unknown", str(exc)) from exc
    version = done.stdout.strip()
    if done.returncode != 0 or not version:
        raise YtdlpError("unknown", done.stderr.strip())
    return version


# --------------------------------------------------------------------------- info


class InfoJob:
    """Fetches metadata for one URL. ``run`` blocks; ``cancel`` may be called from another thread."""

    def __init__(self, url: str):
        self.url = url
        self._proc: subprocess.Popen | None = None
        self._cancelled = threading.Event()

    def cancel(self) -> None:
        self._cancelled.set()
        if self._proc is not None:
            kill_tree(self._proc)

    def run(self, timeout: float = 120.0) -> VideoInfo:
        kind = classify_url(self.url)
        if kind != "video":
            raise YtdlpError("playlist" if kind == "playlist" else "bad_url")
        url = self.url.strip()
        _require_tools()
        args = _base_args() + ["--no-warnings", "-J", "--flat-playlist", "--playlist-items", "1", "--", url]
        try:
            self._proc = _spawn(args, merge_stderr=False)
        except OSError as exc:
            raise YtdlpError("unknown", str(exc)) from exc
        try:
            out, err = self._proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            kill_tree(self._proc)
            self._proc.communicate()
            raise YtdlpError("network", "timed out") from None
        if self._cancelled.is_set():
            raise YtdlpError("cancelled")
        if self._proc.returncode != 0:
            text = _last_error_line(err)
            raise YtdlpError(classify_error(text), text)
        try:
            return parse_info(json.loads(out))
        except InfoError as exc:
            raise YtdlpError(exc.code) from exc
        except ValueError as exc:
            raise YtdlpError("unknown", str(exc)) from exc


def _last_error_line(text: str) -> str:
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    for line in reversed(lines):
        if line.startswith("ERROR:"):
            return line[len("ERROR:"):].strip()
    return lines[-1] if lines else ""


# ----------------------------------------------------------------------- progress


@dataclass(frozen=True)
class ProgressState:
    phase: str                  # preparing | downloading | merging | converting | finalizing
    fraction: float             # overall, 0..1, never decreases
    part: int = 0               # 1-based index of the stream being downloaded
    parts: int = 0
    speed: float | None = None  # bytes per second
    eta: int | None = None      # seconds, for the current stream


def _num(text: str) -> float | None:
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def _sizes(text: str) -> list[float | None]:
    try:
        value = json.loads(text)
    except ValueError:
        return []
    if not isinstance(value, list):
        return []
    return [float(v) if isinstance(v, (int, float)) and v > 0 else None for v in value]


class ProgressTracker:
    """Folds yt-dlp's per-file progress into one bar that only moves forward.

    A merged download is two downloads (video, audio) followed by
    post-processing, so each file's 0-100% is mapped onto its share of the
    whole instead of being shown directly.
    """

    _PP_PHASES = {"Merger": "merging", "ExtractAudio": "converting", "VideoConvertor": "converting",
                  "VideoRemuxer": "converting"}

    def __init__(self) -> None:
        self._weights: list[float] = [1.0]
        self._done_parts = 0
        self._fraction = 0.0
        self._phase = "preparing"

    @property
    def state(self) -> ProgressState:
        return ProgressState(self._phase, self._fraction)

    def feed(self, line: str) -> ProgressState | None:
        """Consume one output line; return a new state when the line changed it."""
        if line.startswith(_PLAN):
            self._plan(line[len(_PLAN):])
            return None
        if line.startswith(_DL):
            return self._download(line[len(_DL):].split("|"))
        if line.startswith(_PP):
            return self._postprocess(line[len(_PP):].split("|"))
        return None

    def _plan(self, payload: str) -> None:
        exact, approx, *_ = payload.split("|") + ["", ""]
        sizes = _sizes(exact)
        fallback = _sizes(approx)
        if len(fallback) == len(sizes):
            sizes = [a if a is not None else b for a, b in zip(sizes, fallback)]
        elif not sizes:
            sizes = fallback
        if len(sizes) < 2:
            self._weights = [1.0]
        elif all(s is not None for s in sizes):
            total = sum(sizes)  # type: ignore[arg-type]
            self._weights = [s / total for s in sizes]  # type: ignore[operator]
        else:
            self._weights = [1.0 / len(sizes)] * len(sizes)

    def _advance(self, fraction: float) -> None:
        self._fraction = max(self._fraction, min(fraction, 1.0))

    def _download(self, fields: list[str]) -> ProgressState | None:
        if len(fields) < 8:
            return None
        status = fields[0]
        index = min(self._done_parts, len(self._weights) - 1)
        before = sum(self._weights[:index])
        weight = self._weights[index]
        parts = len(self._weights)

        if status == "finished":
            self._done_parts += 1
            self._advance(DOWNLOAD_SHARE * (before + weight))
            self._phase = "downloading"
            return ProgressState("downloading", self._fraction, min(index + 1, parts), parts)
        if status != "downloading":
            return None

        downloaded = _num(fields[1])
        total = _num(fields[2]) or _num(fields[3])
        frag_index, frag_count = _num(fields[6]), _num(fields[7])
        if downloaded is not None and total:
            part_fraction = downloaded / total
        elif frag_index is not None and frag_count:
            part_fraction = frag_index / frag_count
        else:
            part_fraction = 0.0
        self._advance(DOWNLOAD_SHARE * (before + weight * min(max(part_fraction, 0.0), 1.0)))
        self._phase = "downloading"
        eta = _num(fields[5])
        return ProgressState("downloading", self._fraction, index + 1, parts,
                             _num(fields[4]), int(eta) if eta is not None else None)

    def _postprocess(self, fields: list[str]) -> ProgressState | None:
        if len(fields) < 2 or fields[0] != "started":
            return None
        self._phase = self._PP_PHASES.get(fields[1], "finalizing")
        self._advance(DOWNLOAD_SHARE)
        return ProgressState(self._phase, self._fraction)


# ----------------------------------------------------------------------- download


@dataclass(frozen=True)
class DownloadResult:
    status: str                 # ok | exists | cancelled | error
    filepath: str = ""
    error_code: str = ""
    error_text: str = ""


def download_args(request: DownloadRequest, tmp_dir: Path) -> list[str]:
    """Full yt-dlp command line for a download request."""
    return _base_args() + [
        "--newline", "--no-quiet", "--progress",
        # Belt and braces: URLs are already limited to single videos, and this
        # guarantees one item at most even if a URL shape was misjudged.
        "--playlist-items", "1",
        "-P", f"home:{request.output_dir}",
        "-P", f"temp:{tmp_dir}",
        "-o", "%(title).150B.%(ext)s",
        "--progress-template", _PROGRESS_TEMPLATE,
        "--progress-template", _PP_TEMPLATE,
        "--print", _PLAN_TEMPLATE,
        "--print", _FILE_TEMPLATE,
        *format_args(request),
        *request.extra_args,
        "--", request.url,
    ]


class DownloadJob:
    """One download. ``run`` blocks until it ends; ``cancel`` is safe from any thread."""

    def __init__(self, request: DownloadRequest,
                 on_progress: Callable[[ProgressState], None] | None = None,
                 on_log: Callable[[str], None] | None = None):
        self.request = request
        self._on_progress = on_progress or (lambda state: None)
        self._on_log = on_log or (lambda line: None)
        self._proc: subprocess.Popen | None = None
        self._cancelled = threading.Event()
        self._lock = threading.Lock()

    def cancel(self) -> None:
        self._cancelled.set()
        with self._lock:
            proc = self._proc
        if proc is not None:
            kill_tree(proc)

    def run(self) -> DownloadResult:
        try:
            self.request.validate()
        except ValueError as exc:
            if str(exc) != "url":
                return DownloadResult("error", error_code="unknown", error_text=str(exc))
            code = "playlist" if classify_url(self.request.url) == "playlist" else "bad_url"
            return DownloadResult("error", error_code=code)
        missing = paths.missing_tools()
        if missing:
            return DownloadResult("error", error_code="missing_tools", error_text=", ".join(missing))

        out_dir = Path(self.request.output_dir)
        tmp_dir = out_dir / f".ytdl-tmp-{uuid.uuid4().hex[:8]}"
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
            tmp_dir.mkdir()
        except OSError as exc:
            return DownloadResult("error", error_code="permission", error_text=str(exc))

        try:
            return self._run(tmp_dir)
        finally:
            _remove_tree(tmp_dir)

    def _run(self, tmp_dir: Path) -> DownloadResult:
        tracker = ProgressTracker()
        filepath = ""
        already = False
        errors: list[str] = []

        try:
            proc = _spawn(download_args(self.request, tmp_dir), merge_stderr=True)
        except OSError as exc:
            return DownloadResult("error", error_code="unknown", error_text=str(exc))
        with self._lock:
            self._proc = proc
        if self._cancelled.is_set():
            kill_tree(proc)

        self._on_progress(tracker.state)
        assert proc.stdout is not None
        for raw in proc.stdout:
            line = raw.rstrip("\r\n")
            if not line:
                continue
            if line.startswith(_FILE):
                filepath = line[len(_FILE):]
                continue
            state = tracker.feed(line)
            if state is not None:
                self._on_progress(state)
                continue
            if line.startswith("@@"):
                continue
            if line.startswith("ERROR:"):
                errors.append(line[len("ERROR:"):].strip())
            elif line.startswith("[download]") and line.endswith("has already been downloaded"):
                already = True
            self._on_log(line)
        proc.stdout.close()
        returncode = proc.wait()

        if self._cancelled.is_set():
            return DownloadResult("cancelled")
        if returncode != 0 or (not filepath and errors):
            text = errors[-1] if errors else f"yt-dlp exited with code {returncode}"
            return DownloadResult("error", error_code=classify_error(text), error_text=text)
        if not filepath:
            return DownloadResult("error", error_code="unknown", error_text="no output file reported")
        if already:
            return DownloadResult("exists", filepath=filepath)
        self._on_progress(ProgressState("finalizing", 1.0))
        return DownloadResult("ok", filepath=filepath)


def _remove_tree(path: Path, attempts: int = 10) -> None:
    """Delete a temp folder; retries because killed children release handles a moment later."""
    for _ in range(attempts):
        shutil.rmtree(path, ignore_errors=True)
        if not path.exists():
            return
        time.sleep(0.2)
