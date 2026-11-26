"""A headless end-to-end check of a build:  YTDownloader.exe --self-test <result.json> [url]

It proves the things only a packaged copy can prove: that the bundled tools are
found relative to the exe wherever the folder was moved to, that they can be
started without anything on PATH, and that a real video and a real MP3 come out
the other end. The result is written as JSON because a windowed exe has no
console to print to. Exit code 0 means every check passed.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path

from . import __version__
from .core import paths
from .core.formats import DownloadRequest
from .core.ytdlp import DownloadJob, InfoJob, core_version

DEFAULT_URL = "https://www.youtube.com/watch?v=jNQXAC9IVRw"   # 19 seconds, 240p


def _probe(path: str) -> dict:
    done = subprocess.run(
        [str(paths.tool("ffprobe")), "-v", "error", "-show_entries", "stream=codec_type,codec_name,height",
         "-of", "json", path],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", check=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return {s["codec_type"]: s for s in json.loads(done.stdout)["streams"]}


def _tool_banner(name: str) -> str:
    flag = "--version" if name in ("yt-dlp", "deno") else "-version"
    done = subprocess.run(
        [str(paths.tool(name)), flag], stdin=subprocess.DEVNULL, capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return (done.stdout.strip().splitlines() or [""])[0]


def run(result_path: str, url: str = DEFAULT_URL) -> int:
    report: dict = {
        "app_version": __version__,
        "frozen": paths.is_frozen(),
        "app_root": str(paths.app_root()),
        "cwd": os.getcwd(),
        "path_env": os.environ.get("PATH", ""),
        "checks": {},
        "ok": False,
    }
    checks = report["checks"]

    def check(name: str, func) -> bool:
        try:
            checks[name] = {"ok": True, "detail": func()}
            return True
        except Exception as exc:  # noqa: BLE001 - every failure belongs in the report
            checks[name] = {"ok": False, "detail": f"{type(exc).__name__}: {exc}",
                            "trace": traceback.format_exc(limit=4)}
            return False

    def tools_present():
        missing = paths.missing_tools()
        if missing:
            raise FileNotFoundError(", ".join(missing))
        return {name: _tool_banner(name) for name in paths.TOOLS}

    def assets_present():
        names = sorted(p.name for p in paths.assets_dir().glob("*.svg"))
        if len(names) < 2:
            raise FileNotFoundError(f"assets missing in {paths.assets_dir()}")
        if not paths.icon_path().is_file():
            raise FileNotFoundError(f"icon missing: {paths.icon_path()}")
        return names + [paths.icon_path().name]

    def info():
        data = InfoJob(url).run()
        return {"title": data.title, "heights": list(data.heights_best)}

    def video(out_dir: str):
        result = DownloadJob(DownloadRequest(url=url, output_dir=out_dir, kind="video",
                                             video_mode="compat", video_height=0)).run()
        if result.status != "ok":
            raise RuntimeError(f"{result.status} {result.error_code} {result.error_text}")
        streams = _probe(result.filepath)
        if streams["video"]["codec_name"] != "h264" or "audio" not in streams:
            raise RuntimeError(f"unexpected streams: {streams}")
        return {"file": Path(result.filepath).name, "video": streams["video"]["codec_name"],
                "height": streams["video"]["height"], "audio": streams["audio"]["codec_name"]}

    def audio(out_dir: str):
        result = DownloadJob(DownloadRequest(url=url, output_dir=out_dir, kind="audio",
                                             audio_format="mp3", mp3_bitrate=192)).run()
        if result.status != "ok":
            raise RuntimeError(f"{result.status} {result.error_code} {result.error_text}")
        streams = _probe(result.filepath)
        if streams["audio"]["codec_name"] != "mp3":
            raise RuntimeError(f"unexpected streams: {streams}")
        return {"file": Path(result.filepath).name, "audio": "mp3"}

    def update_lookup():
        # Read-only on purpose: it proves this build can reach the update source over
        # HTTPS and read the release, without replacing anything in the build under test.
        from .core import updater
        release = updater.latest_release(updater.YTDLP_REPO)
        for name in (updater.YTDLP_ASSET, updater.YTDLP_SUMS):
            if name not in release.assets:
                raise RuntimeError(f"release {release.tag} has no {name}")
        digest = updater.parse_checksums(
            updater._http_get_bytes(release.assets[updater.YTDLP_SUMS]).decode("utf-8", "replace"),
            updater.YTDLP_ASSET)
        current = core_version()
        return {"latest": release.tag, "bundled": current,
                "update_available": updater.is_newer(release.tag, current), "checksum_listed": bool(digest)}

    passed = check("tools", tools_present)
    passed = check("assets", assets_present) and passed
    if passed:
        passed = check("core_version", core_version) and passed
        passed = check("update_lookup", update_lookup) and passed
        passed = check("info", info) and passed
        with tempfile.TemporaryDirectory(prefix="ytdl self test 測試 ") as out_dir:
            passed = check("video_mp4", lambda: video(out_dir)) and passed
            passed = check("audio_mp3", lambda: audio(out_dir)) and passed
            checks["leftovers"] = {"ok": True, "detail": sorted(p.name for p in Path(out_dir).iterdir())}

    report["ok"] = passed
    Path(result_path).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if passed else 1


def main(argv: list[str]) -> int:
    index = argv.index("--self-test")
    args = argv[index + 1:]
    if not args:
        return 2
    return run(args[0], args[1] if len(args) > 1 else DEFAULT_URL)
