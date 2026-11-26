"""End-to-end tests that really download from YouTube through the app's own core.

Skipped unless YTDL_NETWORK_TESTS=1, because they need the network and the
bundled tools in ./bin.
"""

import json
import os
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path

from ytdownloader.core import paths
from ytdownloader.core.formats import DownloadRequest
from ytdownloader.core.ytdlp import DownloadJob, InfoJob, YtdlpError

SHORT = "https://www.youtube.com/watch?v=jNQXAC9IVRw"      # 19 s, 240p
LONGER = "https://www.youtube.com/watch?v=C5wo01koSfc"     # ~2 min, up to 2160p
GONE = "https://www.youtube.com/watch?v=BaW_jenozKc"
PLAYLIST = "https://www.youtube.com/playlist?list=PLBCF2DAC6FFB574DE"


def wait_until(test, condition, seconds, what):
    """Run a real Qt event loop until ``condition`` holds.

    Do not replace this with a loop around QTest.qWait: that keeps hold of
    Python's interpreter lock between events, which starves worker threads.
    A 22 MB download that takes about a second then takes over three minutes,
    and the test measures the harness instead of the app.
    """
    import time
    from PySide6.QtCore import QEventLoop, QTimer

    if condition():
        return
    loop = QEventLoop()
    timer = QTimer()
    timer.setInterval(50)
    deadline = time.monotonic() + seconds

    def tick():
        if condition() or time.monotonic() > deadline:
            loop.quit()

    timer.timeout.connect(tick)
    timer.start()
    loop.exec()
    timer.stop()
    if not condition():
        test.fail(f"timed out waiting for {what}")


def probe(path: str) -> dict:
    out = subprocess.run(
        [str(paths.tool("ffprobe")), "-v", "error", "-show_entries",
         "stream=codec_type,codec_name,height,bit_rate", "-of", "json", path],
        capture_output=True, text=True, encoding="utf-8", check=True,
    ).stdout
    return {s["codec_type"]: s for s in json.loads(out)["streams"]}


@unittest.skipUnless(os.environ.get("YTDL_NETWORK_TESTS") == "1", "set YTDL_NETWORK_TESTS=1 to run")
class NetworkTests(unittest.TestCase):
    def setUp(self):
        self.assertEqual(paths.missing_tools(), [])
        self._tmp = tempfile.TemporaryDirectory(prefix="ytdl 測試 ")
        self.addCleanup(self._tmp.cleanup)
        self.out = Path(self._tmp.name)

    def run_job(self, **kw):
        states = []
        job = DownloadJob(DownloadRequest(output_dir=str(self.out), **kw), on_progress=states.append)
        return job.run(), states

    def leftovers(self):
        return sorted(p.name for p in self.out.iterdir())

    def test_info(self):
        info = InfoJob(LONGER).run()
        self.assertIn(2160, info.heights_best)
        self.assertEqual(info.heights_compat[0], 1080)
        self.assertTrue(info.title)
        self.assertGreater(info.duration, 60)

    def test_unavailable_and_playlist_are_reported_by_code(self):
        with self.assertRaises(YtdlpError) as ctx:
            InfoJob(GONE).run()
        self.assertEqual(ctx.exception.code, "unavailable")
        with self.assertRaises(YtdlpError) as ctx:
            InfoJob(PLAYLIST).run()
        self.assertEqual(ctx.exception.code, "playlist")

    def test_compat_video_matches_the_choice_then_reports_exists(self):
        result, states = self.run_job(url=SHORT, kind="video", video_mode="compat", video_height=240)
        self.assertEqual(result.status, "ok", result)
        streams = probe(result.filepath)
        self.assertEqual((streams["video"]["codec_name"], streams["video"]["height"]), ("h264", 240))
        self.assertEqual(streams["audio"]["codec_name"], "aac")
        self.assertTrue(result.filepath.endswith(".mp4"))
        fractions = [s.fraction for s in states]
        self.assertEqual(fractions, sorted(fractions))
        self.assertEqual(fractions[-1], 1.0)
        self.assertIn("merging", [s.phase for s in states])
        self.assertEqual(max(s.parts for s in states), 2)
        self.assertEqual(self.leftovers(), [Path(result.filepath).name])

        again, _ = self.run_job(url=SHORT, kind="video", video_mode="compat", video_height=240)
        self.assertEqual((again.status, again.filepath), ("exists", result.filepath))
        self.assertEqual(self.leftovers(), [Path(result.filepath).name])

    def test_height_cap_is_respected_on_a_high_resolution_video(self):
        result, _ = self.run_job(url=LONGER, kind="video", video_mode="best", video_height=360)
        self.assertEqual(result.status, "ok", result)
        self.assertEqual(probe(result.filepath)["video"]["height"], 360)

    def test_mp3_bitrate(self):
        result, states = self.run_job(url=SHORT, kind="audio", audio_format="mp3", mp3_bitrate=128)
        self.assertEqual(result.status, "ok", result)
        streams = probe(result.filepath)
        self.assertEqual(streams["audio"]["codec_name"], "mp3")
        self.assertEqual(int(streams["audio"]["bit_rate"]), 128000)
        self.assertIn("converting", [s.phase for s in states])
        self.assertEqual(self.leftovers(), [Path(result.filepath).name])

    def test_mp3_that_already_exists_is_left_untouched(self):
        first, _ = self.run_job(url=SHORT, kind="audio", audio_format="mp3", mp3_bitrate=192)
        self.assertEqual(first.status, "ok", first)
        before = (os.path.getmtime(first.filepath), os.path.getsize(first.filepath))
        second, _ = self.run_job(url=SHORT, kind="audio", audio_format="mp3", mp3_bitrate=192)
        self.assertEqual((second.status, second.filepath), ("exists", first.filepath), second)
        self.assertEqual((os.path.getmtime(first.filepath), os.path.getsize(first.filepath)), before)
        self.assertEqual(self.leftovers(), [Path(first.filepath).name])

    def test_original_audio_is_not_reencoded_to_another_codec(self):
        m4a, _ = self.run_job(url=SHORT, kind="audio", audio_format="m4a")
        self.assertEqual(m4a.status, "ok", m4a)
        self.assertEqual(probe(m4a.filepath)["audio"]["codec_name"], "aac")
        opus, _ = self.run_job(url=SHORT, kind="audio", audio_format="opus")
        self.assertEqual(opus.status, "ok", opus)
        self.assertEqual(probe(opus.filepath)["audio"]["codec_name"], "opus")

    def test_cancel_stops_quickly_and_leaves_nothing_behind(self):
        started = threading.Event()
        job = DownloadJob(
            DownloadRequest(url=LONGER, output_dir=str(self.out), kind="video", video_mode="best",
                            video_height=2160, extra_args=["--limit-rate", "200K"]),
            on_progress=lambda s: started.set() if s.phase == "downloading" else None,
        )
        box = {}
        thread = threading.Thread(target=lambda: box.setdefault("result", job.run()))
        thread.start()
        self.assertTrue(started.wait(90), "download never started")
        job.cancel()
        thread.join(30)
        self.assertFalse(thread.is_alive(), "job did not stop after cancel")
        self.assertEqual(box["result"].status, "cancelled")
        self.assertEqual(self.leftovers(), [])


@unittest.skipUnless(os.environ.get("YTDL_NETWORK_TESTS") == "1", "set YTDL_NETWORK_TESTS=1 to run")
class UpdaterNetworkTests(unittest.TestCase):
    """The real GitHub release, the real checksum file, the real executable."""

    def test_latest_release_lists_the_files_the_updater_needs(self):
        from ytdownloader.core import updater
        release = updater.latest_release(updater.YTDLP_REPO)
        self.assertRegex(release.tag, r"^\d{4}\.\d{2}\.\d{2}")
        self.assertIn(updater.YTDLP_ASSET, release.assets)
        self.assertIn(updater.YTDLP_SUMS, release.assets)

    def test_install_into_an_empty_folder_downloads_verifies_and_runs(self):
        from unittest import mock
        from ytdownloader.core import updater, ytdlp
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "yt-dlp.exe"
            seen = []
            with mock.patch.object(updater.paths, "tool", return_value=target), \
                 mock.patch.object(updater, "core_version", side_effect=ytdlp.YtdlpError("missing_tools")):
                result = updater.update_core(seen.append)
            self.assertEqual(result.status, "updated")
            self.assertEqual(result.old_version, "")
            self.assertEqual(result.new_version, updater.latest_release(updater.YTDLP_REPO).tag)
            self.assertEqual(ytdlp.exe_version(target), result.new_version)
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ["yt-dlp.exe"])
            self.assertTrue(seen and seen == sorted(seen) and seen[-1] == 1.0, seen[-3:])


@unittest.skipUnless(os.environ.get("YTDL_NETWORK_TESTS") == "1", "set YTDL_NETWORK_TESTS=1 to run")
class GuiNetworkTests(unittest.TestCase):
    """Drive the real window (kept off-screen) through a real lookup and download."""

    def wait_for(self, condition, seconds, what):
        wait_until(self, condition, seconds, what)

    def test_paste_lookup_download(self):
        from unittest import mock
        from PySide6.QtCore import Qt
        from ytdownloader.app import create_app, create_window
        from ytdownloader.core import settings as settings_store
        from ytdownloader.core.settings import Settings
        from ytdownloader.i18n import tr

        from ytdownloader.ui import main_window

        app = create_app([])
        # The start-up check really runs here. Answer "later" for it, so the day a newer
        # yt-dlp is released this test neither blocks on a dialog nor updates ./bin.
        with tempfile.TemporaryDirectory(prefix="ytdl gui 測試 ") as tmp, mock.patch.object(settings_store, "save"), \
                mock.patch.object(main_window.MainWindow, "_ask_core_update", return_value=False):
            window = create_window(app, Settings(output_dir=tmp, theme="dark", language="zh_TW", video_height=240))
            window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
            window.show()
            window.start_background_checks()
            try:
                window.url_edit.setText(SHORT)
                window._submit_url()
                self.assertEqual(window.info_message.text(), tr("info.loading"))
                self.wait_for(lambda: window._info is not None, 120, "video info")
                self.assertEqual(window.video_title.fullText(), "Me at the zoo")
                self.assertEqual(window.quality_combo.currentData(), 240)
                self.wait_for(lambda: window.thumb.pixmap() is not None and not window.thumb.pixmap().isNull(),
                              30, "thumbnail")
                self.wait_for(lambda: bool(window._core_version), 30, "core version")
                self.assertIn(window._core_version, window.core_label.fullText())

                window.download_button.click()
                self.assertEqual(window.download_button.text(), tr("act.cancel"))
                self.wait_for(lambda: window._download is None, 180, "download to finish")
                self.assertEqual(window.status_label.property("tone"), "success", window.status_label.text())
                files = sorted(p.name for p in Path(tmp).iterdir())
                self.assertEqual(files, ["Me at the zoo.mp4"])
                streams = probe(str(Path(tmp) / files[0]))
                self.assertEqual((streams["video"]["codec_name"], streams["video"]["height"]), ("h264", 240))
                self.assertFalse(window.show_button.isHidden())
                shot = os.environ.get("YTDL_GUI_SHOT")
                if shot:
                    window.grab().save(shot)
            finally:
                window.close()

    def _window_downloading(self, tmp):
        """A window with a large download under way, far from finishing."""
        from PySide6.QtCore import Qt
        from ytdownloader.app import create_app, create_window
        from ytdownloader.core.settings import Settings

        app = create_app([])
        window = create_window(app, Settings(output_dir=tmp, theme="light", language="en",
                                             video_mode="best", video_height=0))
        window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        window.show()
        window.url_edit.setText(LONGER)
        window._fetch_timer.stop()          # skip the lookup; a download does not need it
        window.download_button.click()
        self.wait_for(lambda: window._progress is not None and window._progress.phase == "downloading",
                      120, "download to start")
        return window

    def test_cancel_button_stops_the_download_and_cleans_up(self):
        from unittest import mock
        from ytdownloader.core import settings as settings_store
        from ytdownloader.i18n import tr

        with tempfile.TemporaryDirectory(prefix="ytdl gui cancel ") as tmp, mock.patch.object(settings_store, "save"):
            window = self._window_downloading(tmp)
            try:
                self.assertEqual(window.download_button.text(), tr("act.cancel"))
                window.download_button.click()
                self.assertEqual(window.status_label.text(), tr("status.cancelling"))
                self.assertFalse(window.download_button.isEnabled())
                self.wait_for(lambda: window._download is None, 30, "cancel to finish")
                self.assertEqual(window.status_label.text(), tr("status.cancelled"))
                self.assertEqual(window.download_button.text(), tr("act.download"))
                self.assertTrue(window.download_button.isEnabled())
                self.assertTrue(window.url_edit.isEnabled())
                self.assertEqual(window.progress_bar.value(), 0)
                self.assertEqual(list(Path(tmp).iterdir()), [])
            finally:
                window.close()

    def test_closing_the_window_mid_download_asks_then_cancels_and_cleans_up(self):
        from unittest import mock
        from ytdownloader.core import settings as settings_store
        from ytdownloader.ui import main_window

        class FakeBox:
            """Stands in for the confirmation dialog and presses the chosen button."""
            Icon = main_window.QMessageBox.Icon
            ButtonRole = main_window.QMessageBox.ButtonRole
            answer = "keep"
            shown = 0

            def __init__(self, *_):
                self.buttons = []
            def setIcon(self, *_): pass
            def setWindowTitle(self, *_): pass
            def setText(self, *_): pass
            def setDefaultButton(self, *_): pass
            def addButton(self, *_):
                self.buttons.append(object())
                return self.buttons[-1]
            def exec(self):
                FakeBox.shown += 1
            def clickedButton(self):
                return self.buttons[0] if FakeBox.answer == "close" else self.buttons[1]

        with tempfile.TemporaryDirectory(prefix="ytdl gui close ") as tmp, \
                mock.patch.object(settings_store, "save"), mock.patch.object(main_window, "QMessageBox", FakeBox):
            window = self._window_downloading(tmp)
            try:
                self.assertFalse(window.close())                # "keep downloading": stays open
                self.assertEqual(FakeBox.shown, 1)
                self.assertIsNotNone(window._download)
                self.assertTrue(window._download.isRunning())

                FakeBox.answer = "close"
                self.assertTrue(window.close())                 # confirmed: cancels, waits, closes
                self.assertEqual(FakeBox.shown, 2)
                self.assertFalse(any(t.isRunning() for t in window._threads))
                self.assertEqual(list(Path(tmp).iterdir()), [])
            finally:
                FakeBox.answer = "close"
                window.close()


@unittest.skipUnless(os.environ.get("YTDL_NETWORK_TESTS") == "1" and os.environ.get("YTDL_OLD_CORE"),
                     "set YTDL_NETWORK_TESTS=1 and YTDL_OLD_CORE=<path to an old yt-dlp executable> to run")
class OutdatedCoreTests(unittest.TestCase):
    """The whole story with a genuinely old yt-dlp standing in for bin/yt-dlp.exe.

    Old core -> lookup fails -> the window recommends updating -> the update really
    replaces the old file with the current official release -> the lookup is retried
    and works. A copy of the old executable is used; the original is never touched.
    """

    def wait_for(self, condition, seconds, what):
        wait_until(self, condition, seconds, what)

    def test_old_core_fails_then_update_and_retry_succeed(self):
        import shutil
        from unittest import mock
        from PySide6.QtCore import Qt
        from ytdownloader.app import create_app, create_window
        from ytdownloader.core import settings as settings_store, updater, ytdlp
        from ytdownloader.core.settings import Settings
        from ytdownloader.i18n import tr
        from ytdownloader.ui import main_window

        import time
        clock = {"t": time.perf_counter()}

        def lap(label):
            now = time.perf_counter()
            print(f"\n  [{now - clock['t']:6.1f} s] {label}", end="", flush=True)
            clock["t"] = now

        app = create_app([])
        with tempfile.TemporaryDirectory(prefix="ytdl old core ") as tmp:
            target = Path(tmp) / "yt-dlp.exe"
            shutil.copy2(os.environ["YTDL_OLD_CORE"], target)
            old_version = ytdlp.exe_version(target)
            latest = updater.latest_release(updater.YTDLP_REPO).tag
            self.assertTrue(updater.is_newer(latest, old_version), (old_version, latest))

            real_tool = paths.tool
            with mock.patch.object(paths, "tool", side_effect=lambda n: target if n == "yt-dlp" else real_tool(n)), \
                    mock.patch.object(settings_store, "save"), \
                    mock.patch.object(main_window.MainWindow, "_ask_core_update", return_value=False) as ask:
                window = create_window(app, Settings(output_dir=tmp, theme="light", language="zh_TW"))
                window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
                window.show()
                window.start_background_checks()
                try:
                    # Start-up: the newer release is found, the user is asked, and answers "later".
                    lap("window up")
                    self.wait_for(lambda: window._core_latest == latest, 60, "start-up core check")
                    lap("start-up check answered")
                    self.assertEqual(window._core_version, old_version)
                    ask.assert_called_once_with(old_version, latest)
                    self.assertEqual(window.core_label.fullText(),
                                     tr("core.version_new", v=old_version, latest=latest))

                    # Later, a lookup fails because the core is too old.
                    window.url_edit.setText(SHORT)
                    window._submit_url()
                    self.wait_for(lambda: window._info_failed, 120, "the lookup to fail")
                    lap("lookup failed")
                    print(f"\n  old core {old_version} failed with code={window._info_error_code!r}: "
                          f"{window._info_detail[:160]!r}")
                    self.assertIn(window._info_error_code, ytdlp.CORE_MAY_FIX)
                    advice = tr("advice.update", current=old_version, latest=latest)
                    self.assertIn(advice, window.info_message.text())
                    self.assertFalse(window.info_update_button.isHidden())
                    shot = os.environ.get("YTDL_ADVICE_SHOT")
                    if shot:
                        window.grab().save(shot)

                    # The user takes the advice: a real download, checksum, test run and swap.
                    window.info_update_button.click()
                    self.wait_for(lambda: window._core_update is None, 240, "the core update")
                    lap("core update finished")
                    self.assertEqual(ytdlp.exe_version(target), latest)
                    self.assertEqual(sorted(p.name for p in Path(tmp).iterdir() if p.is_file()), ["yt-dlp.exe"])
                    self.assertEqual(window._core_version, latest)

                    # The failed lookup is retried on its own and now works.
                    self.wait_for(lambda: window._info is not None, 120, "the retried lookup")
                    lap("retried lookup succeeded")
                    self.assertEqual(window.video_title.fullText(), "Me at the zoo")
                    self.assertTrue(window.info_update_button.isHidden())
                    self.assertTrue(window.retry_button.isHidden())
                finally:
                    window.close()
                    lap("window closed")


if __name__ == "__main__":
    unittest.main()
