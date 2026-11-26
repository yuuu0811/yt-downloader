"""Offline unit tests for the core modules (no network, no GUI)."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ytdownloader.core import formats, paths, settings, updater, ytdlp
from ytdownloader.core.formats import DownloadRequest
from ytdownloader.core.ytdlp import DOWNLOAD_SHARE, ProgressTracker

FIXTURES = Path(__file__).parent / "fixtures"
URL = "https://www.youtube.com/watch?v=jNQXAC9IVRw"


class UrlTests(unittest.TestCase):
    def test_accepts_single_video_urls(self):
        for url in (URL, "https://youtu.be/jNQXAC9IVRw", "https://youtu.be/jNQXAC9IVRw?t=5",
                    "  https://music.youtube.com/watch?v=x  ", "http://m.youtube.com/watch?v=x",
                    "https://www.youtube.com/shorts/abcdefghijk", "https://www.youtube.com/live/abcdefghijk",
                    "https://www.youtube.com/watch?v=jNQXAC9IVRw&list=PL123&index=2"):
            self.assertEqual(formats.classify_url(url), "video", url)
            self.assertEqual(formats.normalise_url(url), url.strip(), url)

    def test_playlist_urls_are_recognised_but_not_downloadable(self):
        url = "https://www.youtube.com/playlist?list=PLBCF2DAC6FFB574DE"
        self.assertEqual(formats.classify_url(url), "playlist")
        self.assertIsNone(formats.normalise_url(url))
        with self.assertRaises(ValueError):
            DownloadRequest(url=url, output_dir="C:/x").validate()

    def test_rejects_everything_else(self):
        for text in ("", "   ", "jNQXAC9IVRw", "--exec calc", "-o x", "ftp://youtube.com/watch?v=x",
                     "https://example.com/watch?v=x", "https://youtube.com.evil.example/watch?v=x",
                     "https://www.youtube.com/watch?v=x --exec calc", "file:///C:/x",
                     "https://www.youtube.com/", "https://www.youtube.com/watch", "https://www.youtube.com/@channel",
                     "https://www.youtube.com/playlist", "https://youtu.be/", "https://youtu.be/short",
                     "https://www.youtube.com/shorts/", "https://[bad"):
            self.assertEqual(formats.classify_url(text), "invalid", text)
            self.assertIsNone(formats.normalise_url(text), text)


class InfoTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((FIXTURES / "info_4k.json").read_text(encoding="utf-8"))

    def test_quality_lists_come_from_format_data(self):
        info = formats.parse_info(self.data)
        self.assertEqual(info.heights_best, (2160, 1440, 1080, 720, 480, 360, 240, 144))
        self.assertEqual(info.heights_compat, (1080, 720, 480, 360, 240, 144))
        self.assertEqual(info.heights("compat"), info.heights_compat)
        self.assertEqual(info.heights("best"), info.heights_best)
        self.assertEqual(info.duration, 128)
        self.assertIn("空拍", info.title)
        self.assertEqual(info.thumbnail_url, "https://i.ytimg.com/vi/C5wo01koSfc/mqdefault.jpg")

    def test_playlist_and_live_are_their_own_outcomes(self):
        with self.assertRaises(formats.InfoError) as ctx:
            formats.parse_info({"_type": "playlist", "entries": []})
        self.assertEqual(ctx.exception.code, "playlist")
        with self.assertRaises(formats.InfoError) as ctx:
            formats.parse_info({**self.data, "is_live": True})
        self.assertEqual(ctx.exception.code, "live")

    def test_tolerates_sparse_data(self):
        info = formats.parse_info({"id": "x", "formats": [{"vcodec": "none"}, {"height": None}, "junk"]})
        self.assertEqual(info.heights_best, ())
        self.assertIsNone(info.thumbnail_url)
        self.assertIsNone(info.duration)

    def test_duration_text(self):
        self.assertEqual(formats.format_duration(19), "0:19")
        self.assertEqual(formats.format_duration(128), "2:08")
        self.assertEqual(formats.format_duration(3725), "1:02:05")
        self.assertEqual(formats.format_duration(None), "")


class SelectorTests(unittest.TestCase):
    def args(self, **kw):
        return formats.format_args(DownloadRequest(url=URL, output_dir="C:/x", **kw))

    def test_compat_video_caps_height_and_requires_h264(self):
        args = self.args(kind="video", video_mode="compat", video_height=1080)
        selector = args[args.index("-f") + 1]
        self.assertTrue(selector.startswith("bv[height<=1080][vcodec^=avc1]+ba[acodec^=mp4a]/"))
        self.assertNotIn("bv*", selector)
        self.assertEqual(args[args.index("--merge-output-format") + 1], "mp4")

    def test_best_video_has_no_codec_filter(self):
        args = self.args(kind="video", video_mode="best", video_height=1440)
        selector = args[args.index("-f") + 1]
        self.assertTrue(selector.startswith("bv[height<=1440]+ba[acodec^=mp4a]/"))
        self.assertNotIn("avc1", selector)

    def test_zero_height_means_no_cap(self):
        selector = self.args(kind="video", video_mode="best", video_height=0)[1]
        self.assertNotIn("height", selector)

    def test_audio_variants(self):
        mp3 = self.args(kind="audio", audio_format="mp3", mp3_bitrate=320)
        self.assertEqual(mp3[mp3.index("--audio-format") + 1], "mp3")
        self.assertEqual(mp3[mp3.index("--audio-quality") + 1], "320K")
        m4a = self.args(kind="audio", audio_format="m4a")
        self.assertEqual(m4a[m4a.index("--audio-format") + 1], "m4a")
        self.assertNotIn("--audio-quality", m4a)
        opus = self.args(kind="audio", audio_format="opus")
        self.assertIn("ba[acodec=opus]", opus[opus.index("-f") + 1])

    def test_invalid_requests_are_refused(self):
        for bad in (dict(kind="gif"), dict(video_mode="x"), dict(video_height=-1),
                    dict(audio_format="wav"), dict(mp3_bitrate=999)):
            with self.assertRaises(ValueError):
                self.args(**bad)
        with self.assertRaises(ValueError):
            formats.format_args(DownloadRequest(url="--exec calc", output_dir="C:/x"))


class CommandLineTests(unittest.TestCase):
    def test_tools_are_passed_by_explicit_path_and_url_is_last(self):
        request = DownloadRequest(url=URL, output_dir=r"C:\out dir")
        args = ytdlp.download_args(request, Path(r"C:\out dir\.tmp"))
        self.assertEqual(Path(args[0]), paths.tool("yt-dlp"))
        self.assertTrue(Path(args[0]).is_absolute())
        self.assertEqual(args[args.index("--js-runtimes") + 1], f"deno:{paths.tool('deno')}")
        self.assertEqual(Path(args[args.index("--ffmpeg-location") + 1]), paths.bin_dir())
        self.assertIn("--ignore-config", args)
        self.assertEqual(args[args.index("--encoding") + 1], "utf-8")
        self.assertEqual(args[-2:], ["--", URL])
        self.assertIn("--no-playlist", args)
        self.assertEqual(args[args.index("--playlist-items") + 1], "1")
        self.assertIn(r"home:C:\out dir", args)
        self.assertIn(r"temp:C:\out dir\.tmp", args)

    def test_unknown_tool_name_is_rejected(self):
        with self.assertRaises(ValueError):
            paths.tool("calc")

    def test_playlist_and_bad_urls_never_reach_yt_dlp(self):
        with mock.patch.object(ytdlp, "_spawn") as spawn:
            for url, code in (("https://www.youtube.com/playlist?list=PL123", "playlist"),
                              ("https://example.com/watch?v=x", "bad_url"), ("--exec calc", "bad_url")):
                with self.assertRaises(ytdlp.YtdlpError) as ctx:
                    ytdlp.InfoJob(url).run()
                self.assertEqual(ctx.exception.code, code, url)
                result = ytdlp.DownloadJob(DownloadRequest(url=url, output_dir="C:/x")).run()
                self.assertEqual((result.status, result.error_code), ("error", code), url)
            spawn.assert_not_called()


class ProgressTests(unittest.TestCase):
    def dl(self, status, done, total, est="NA", frag="NA|NA"):
        return f"@@DL|{status}|{done}|{total}|{est}|1000.5|7|{frag}"

    def test_merged_download_never_goes_backwards(self):
        tracker = ProgressTracker()
        lines = [
            "@@PLAN|[900, 100]|[900, 100]",
            self.dl("downloading", 0, 900), self.dl("downloading", 450, 900), self.dl("finished", 900, 900),
            self.dl("downloading", 0, 100), self.dl("downloading", 50, 100), self.dl("finished", 100, 100),
            "@@PP|started|Merger", "@@PP|finished|Merger", "@@PP|started|MoveFiles",
        ]
        seen = [state for state in map(tracker.feed, lines) if state is not None]
        fractions = [s.fraction for s in seen]
        self.assertEqual(fractions, sorted(fractions))
        self.assertAlmostEqual(seen[1].fraction, DOWNLOAD_SHARE * 0.45)
        self.assertEqual((seen[1].part, seen[1].parts), (1, 2))
        self.assertAlmostEqual(seen[2].fraction, DOWNLOAD_SHARE * 0.9)
        self.assertEqual((seen[4].part, seen[4].parts), (2, 2))
        self.assertAlmostEqual(seen[4].fraction, DOWNLOAD_SHARE * 0.95)
        self.assertAlmostEqual(seen[5].fraction, DOWNLOAD_SHARE)
        self.assertEqual([s.phase for s in seen[-2:]], ["merging", "finalizing"])
        self.assertEqual(seen[1].eta, 7)
        self.assertAlmostEqual(seen[1].speed, 1000.5)

    def test_single_file_and_missing_totals(self):
        tracker = ProgressTracker()
        tracker.feed("@@PLAN|[]|[]")
        self.assertAlmostEqual(tracker.feed(self.dl("downloading", 50, "NA", est=200)).fraction,
                               DOWNLOAD_SHARE * 0.25)
        state = tracker.feed(self.dl("downloading", "NA", "NA", frag="3|4"))
        self.assertAlmostEqual(state.fraction, DOWNLOAD_SHARE * 0.75)
        self.assertEqual(tracker.feed("@@PP|started|ExtractAudio").phase, "converting")

    def test_unknown_sizes_fall_back_to_equal_shares(self):
        tracker = ProgressTracker()
        tracker.feed("@@PLAN|[null, 100]|[null, null]")
        state = tracker.feed(self.dl("finished", 5, 5))
        self.assertAlmostEqual(state.fraction, DOWNLOAD_SHARE * 0.5)

    def test_garbage_is_ignored(self):
        tracker = ProgressTracker()
        for line in ("", "[youtube] something", "@@DL|downloading", "@@PLAN|not json|x", "@@PP|finished|Merger"):
            self.assertIsNone(tracker.feed(line))
        self.assertEqual(tracker.state.fraction, 0.0)


class ErrorTests(unittest.TestCase):
    def test_classification(self):
        cases = {
            "[youtube] abc: Sign in to confirm you’re not a bot. Use --cookies": "bot_check",
            "[youtube] abc: Private video. Sign in if you've been granted access": "private",
            "[youtube] BaW_jenozKc: This video is unavailable": "unavailable",
            "[youtube] jNQXAC9IVRw: The page needs to be reloaded.": "extraction",
            "[youtube] abc: Requested format is not available. Use --list-formats": "format_unavailable",
            "unable to download video data: HTTP Error 403: Forbidden": "forbidden",
            "Unable to download webpage: <urlopen error [Errno 11001] getaddrinfo failed>": "network",
            "[Errno 28] No space left on device": "disk_full",
            "something nobody has seen before": "unknown",
        }
        for text, code in cases.items():
            self.assertEqual(ytdlp.classify_error(text), code, text)

    def test_which_failures_a_newer_core_might_fix(self):
        self.assertIn("unknown", ytdlp.CORE_MAY_FIX)            # an old core mostly fails in unlisted ways
        self.assertIn("extraction", ytdlp.CORE_MAY_FIX)
        self.assertTrue(ytdlp.CORE_SIDE <= ytdlp.CORE_MAY_FIX)
        for code in ("private", "unavailable", "playlist", "live", "network", "disk_full", "permission",
                     "rate_limited", "members_only", "age_restricted", "geo_blocked", "bad_url", "cancelled"):
            self.assertNotIn(code, ytdlp.CORE_MAY_FIX, code)

    def test_last_error_line(self):
        text = "WARNING: x\nERROR: [youtube] a: first\nnoise\nERROR: [youtube] a: second\n"
        self.assertEqual(ytdlp._last_error_line(text), "[youtube] a: second")
        self.assertEqual(ytdlp._last_error_line(""), "")


class SettingsTests(unittest.TestCase):
    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nested" / "settings.json"
            original = settings.Settings(output_dir="D:\\影片 下載", kind="audio", video_mode="best",
                                         video_height=1440, audio_format="opus", mp3_bitrate=320,
                                         theme="dark", language="zh_TW", check_app_update=False)
            settings.save(original, path)
            self.assertEqual(settings.load(path), original)

    def test_bad_files_fall_back_to_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            self.assertEqual(settings.load(path), settings.Settings())
            path.write_text("{not json", encoding="utf-8")
            self.assertEqual(settings.load(path), settings.Settings())
            path.write_text('{"kind": "gif", "mp3_bitrate": 7, "video_height": "big", "theme": 3,'
                            ' "language": "zh_TW", "surprise": 1}', encoding="utf-8")
            loaded = settings.load(path)
            self.assertEqual((loaded.kind, loaded.mp3_bitrate, loaded.video_height, loaded.theme),
                             ("video", 192, 0, ""))
            self.assertEqual(loaded.language, "zh_TW")


SUMS = (
    "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa  yt-dlp\n"
    "{digest}  yt-dlp.exe\n"
    "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb  yt-dlp_win.zip\n"
)


class UpdaterTests(unittest.TestCase):
    def test_versions(self):
        self.assertEqual(updater.parse_version("2026.11.23"), (2026, 11, 23))
        self.assertEqual(updater.parse_version("v1.2.0"), (1, 2, 0))
        self.assertTrue(updater.is_newer("2026.11.23", "2025.04.30"))
        self.assertTrue(updater.is_newer("v0.2.0", "0.1.9"))
        self.assertFalse(updater.is_newer("2026.11.23", "2026.11.23"))
        self.assertFalse(updater.is_newer("latest", "0.1.0"))

    def test_checksum_listing(self):
        digest = "c" * 64
        self.assertEqual(updater.parse_checksums(SUMS.format(digest=digest), "yt-dlp.exe"), digest)
        with self.assertRaises(updater.UpdateError):
            updater.parse_checksums(SUMS.format(digest=digest), "missing.exe")
        with self.assertRaises(updater.UpdateError):
            updater.parse_checksums("tooshort  yt-dlp.exe\n", "yt-dlp.exe")

    def test_only_https_github_urls_are_fetched(self):
        for url in ("http://github.com/x", "https://example.com/yt-dlp.exe",
                    "https://github.com.evil.example/x", "file:///C:/x"):
            with self.assertRaises(updater.UpdateError, msg=url):
                updater._check_url(url)
        updater._check_url("https://github.com/yt-dlp/yt-dlp/releases/download/x/yt-dlp.exe")
        updater._check_url("https://release-assets.githubusercontent.com/abc")

    def test_bad_repo_name_is_refused_before_any_request(self):
        with mock.patch.object(updater, "_http_get_bytes") as get:
            with self.assertRaises(updater.UpdateError):
                updater.latest_release("../../evil")
            get.assert_not_called()

    def _run_update(self, tmp, *, payload=b"new exe", listed_payload=None, current="2026.01.01",
                    new_runs=True, tag="2026.11.23"):
        """Drive update_core against a fake bin folder and fake network."""
        import hashlib
        target = Path(tmp) / "yt-dlp.exe"
        target.write_bytes(b"old exe")
        release = updater.Release(tag, "", {"yt-dlp.exe": "https://github.com/a", "SHA2-256SUMS": "https://github.com/b"})
        digest = hashlib.sha256(payload if listed_payload is None else listed_payload).hexdigest()

        def fake_download(url, dest, on_progress=None, timeout=60.0, should_cancel=None):
            Path(dest).write_bytes(payload)
            return hashlib.sha256(payload).hexdigest()

        def fake_exe_version(exe, timeout=30.0):
            if Path(exe).read_bytes() == b"old exe":
                return current
            if not new_runs:
                raise ytdlp.YtdlpError("unknown", "crash")
            return tag

        patches = [
            mock.patch.object(updater.paths, "tool", return_value=target),
            mock.patch.object(updater, "core_version", return_value=current),
            mock.patch.object(updater, "latest_release", return_value=release),
            mock.patch.object(updater, "_http_get_bytes", return_value=SUMS.format(digest=digest).encode()),
            mock.patch.object(updater, "_http_download", side_effect=fake_download),
            mock.patch.object(updater, "exe_version", side_effect=fake_exe_version),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        return target

    def test_successful_update_replaces_exe_and_leaves_no_strays(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = self._run_update(tmp)
            result = updater.update_core()
            self.assertEqual((result.status, result.old_version, result.new_version),
                             ("updated", "2026.01.01", "2026.11.23"))
            self.assertEqual(target.read_bytes(), b"new exe")
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ["yt-dlp.exe"])

    def test_already_current_downloads_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = self._run_update(tmp, current="2026.11.23")
            self.assertEqual(updater.update_core().status, "current")
            updater._http_download.assert_not_called()
            self.assertEqual(target.read_bytes(), b"old exe")

    def test_checksum_mismatch_keeps_old_exe(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = self._run_update(tmp, listed_payload=b"something else")
            with self.assertRaises(updater.UpdateError) as ctx:
                updater.update_core()
            self.assertEqual(ctx.exception.code, "checksum")
            self.assertEqual(target.read_bytes(), b"old exe")
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ["yt-dlp.exe"])

    def test_download_that_does_not_run_keeps_old_exe(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = self._run_update(tmp, new_runs=False)
            with self.assertRaises(updater.UpdateError) as ctx:
                updater.update_core()
            self.assertEqual(ctx.exception.code, "invalid")
            self.assertEqual(target.read_bytes(), b"old exe")
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ["yt-dlp.exe"])

    def test_cancelling_just_before_the_swap_keeps_old_exe(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = self._run_update(tmp)
            with self.assertRaises(updater.UpdateError) as ctx:
                updater.update_core(should_cancel=lambda: True)
            self.assertEqual(ctx.exception.code, "cancelled")
            self.assertEqual(target.read_bytes(), b"old exe")
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ["yt-dlp.exe"])

    def test_cancelling_mid_download_stops_reading_and_reports_cancelled(self):
        class FakeResponse:
            headers = {"Content-Length": str(4 * 256 * 1024)}
            reads = 0

            def read(self, size):
                FakeResponse.reads += 1
                return b"x" * size

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "yt-dlp.exe.new"
            seen = []
            with mock.patch.object(updater, "_open", return_value=FakeResponse()):
                with self.assertRaises(updater.UpdateError) as ctx:
                    updater._http_download("https://github.com/x", dest, seen.append,
                                           should_cancel=lambda: len(seen) >= 2)
            self.assertEqual(ctx.exception.code, "cancelled")
            self.assertEqual(FakeResponse.reads, 2)             # stopped at once, not at the end
            dest.unlink()                                       # the file is closed, so this works on Windows

    def test_core_update_check_reports_both_versions_and_never_raises(self):
        release = updater.Release("2026.11.23", "", {})
        with mock.patch.object(updater, "core_version", return_value="2026.10.26"), \
                mock.patch.object(updater, "latest_release", return_value=release) as latest:
            info = updater.check_core_update()
            self.assertEqual((info.current, info.latest, info.available), ("2026.10.26", "2026.11.23", True))
            self.assertLessEqual(latest.call_args.kwargs["timeout"], 10)     # must not hold up closing the app
        with mock.patch.object(updater, "core_version", return_value="2026.11.23"), \
                mock.patch.object(updater, "latest_release", return_value=release):
            self.assertFalse(updater.check_core_update().available)
        with mock.patch.object(updater, "core_version", return_value="2026.10.26"), \
                mock.patch.object(updater, "latest_release", side_effect=updater.UpdateError("network")):
            self.assertIsNone(updater.check_core_update())
        with mock.patch.object(updater, "core_version", side_effect=ytdlp.YtdlpError("missing_tools")), \
                mock.patch.object(updater, "latest_release", return_value=release):
            self.assertIsNone(updater.check_core_update())

    def test_app_update_check(self):
        self.assertIsNone(updater.check_app_update("0.1.0", ""))
        newer = updater.Release("v0.2.0", "https://github.com/o/r/releases/tag/v0.2.0", {})
        with mock.patch.object(updater, "latest_release", return_value=newer):
            self.assertEqual(updater.check_app_update("0.1.0", "o/r"), newer)
            self.assertIsNone(updater.check_app_update("0.2.0", "o/r"))
        with mock.patch.object(updater, "latest_release", side_effect=updater.UpdateError("network")):
            self.assertIsNone(updater.check_app_update("0.1.0", "o/r"))


if __name__ == "__main__":
    unittest.main()
