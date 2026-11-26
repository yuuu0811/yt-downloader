"""Translation-table checks and an off-screen smoke test of the main window (no network)."""

import json
import string
import time
import unittest
from pathlib import Path
from unittest import mock

from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from ytdownloader.app import create_app, create_window
from ytdownloader.core import settings as settings_store
from ytdownloader.core.formats import parse_info
from ytdownloader.core.settings import Settings
from ytdownloader.core.ytdlp import DownloadResult, ProgressState
from ytdownloader.i18n import TABLES, language_for_locale, set_language, tr
from ytdownloader.ui import main_window, theme
from ytdownloader.ui.toggle import ThemeToggle

FIXTURE = Path(__file__).parent / "fixtures" / "info_4k.json"
VIDEO_URL = "https://www.youtube.com/watch?v=C5wo01koSfc"
PLAYLIST_URL = "https://www.youtube.com/playlist?list=PL123"


def placeholders(text: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(text) if name}


class TranslationTests(unittest.TestCase):
    def test_both_languages_define_exactly_the_same_keys(self):
        zh, en = TABLES["zh_TW"], TABLES["en"]
        self.assertEqual(sorted(set(zh) - set(en)), [], "missing from en")
        self.assertEqual(sorted(set(en) - set(zh)), [], "missing from zh_TW")

    def test_placeholders_match_and_nothing_is_empty(self):
        zh, en = TABLES["zh_TW"], TABLES["en"]
        for key in zh:
            self.assertTrue(zh[key].strip() and en[key].strip(), key)
            self.assertEqual(placeholders(zh[key]), placeholders(en[key]), key)

    def test_every_error_code_has_a_message(self):
        from ytdownloader.core import ytdlp
        codes = {code for _, code in ytdlp._ERROR_PATTERNS} | {
            "unknown", "bad_url", "playlist", "live", "missing_tools", "cancelled", "permission"}
        for code in codes:
            self.assertIn(f"err.{code}", TABLES["en"], code)
        for code in ("network", "rate_limited", "checksum", "invalid", "permission", "cancelled"):
            self.assertIn(f"upd.err.{code}", TABLES["en"], code)
        for phase in ("preparing", "downloading", "merging", "converting", "finalizing"):
            self.assertIn(f"status.{phase}", TABLES["en"], phase)

    def test_language_selection(self):
        self.assertEqual(language_for_locale("zh_TW"), "zh_TW")
        self.assertEqual(language_for_locale("zh_HK"), "zh_TW")
        self.assertEqual(language_for_locale("en_US"), "en")
        self.assertEqual(language_for_locale("ja_JP"), "en")
        set_language("nonsense")
        self.assertEqual(tr("act.download"), "Download")
        self.assertEqual(tr("no.such.key"), "no.such.key")


class HelperTests(unittest.TestCase):
    def test_shorten_middle_keeps_the_extension(self):
        self.assertEqual(main_window.shorten_middle("short.mp4"), "short.mp4")
        long_name = "A" * 80 + ".mp4"
        short = main_window.shorten_middle(long_name, 44)
        self.assertEqual(len(short), 44)
        self.assertTrue(short.startswith("AAAA") and short.endswith(".mp4") and "…" in short)

    def test_speed_text(self):
        self.assertEqual(main_window.format_speed(None), "")
        self.assertEqual(main_window.format_speed(512), "512 B/s")
        self.assertEqual(main_window.format_speed(3.4 * 1024 * 1024), "3.4 MB/s")


class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app([])
        cls.info = parse_info(json.loads(FIXTURE.read_text(encoding="utf-8")))

    def setUp(self):
        patcher = mock.patch.object(settings_store, "save")     # never touch the real settings file
        self.saved = patcher.start()
        self.addCleanup(patcher.stop)
        # A failure can make the window ask GitHub for the latest core. Offline tests must not.
        patcher = mock.patch.object(main_window, "CoreUpdateCheckWorker")
        self.check_cls = patcher.start()
        self.addCleanup(patcher.stop)
        # Likewise the look-up for a newer release of this app.
        patcher = mock.patch.object(main_window, "AppUpdateWorker")
        self.app_check_cls = patcher.start()
        self.addCleanup(patcher.stop)
        self.window = create_window(self.app, Settings(output_dir=r"D:\out", theme="light", language="zh_TW"))
        self.window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        self.window.show()
        self.addCleanup(self.window.close)
        QApplication.processEvents()

    def load_video(self):
        w = self.window
        w.url_edit.setText(VIDEO_URL)
        w._fetch_timer.stop()
        w._info_url = VIDEO_URL
        w._on_info_ok(VIDEO_URL, self.info)

    def test_starts_in_the_requested_language_and_theme(self):
        w = self.window
        self.assertEqual(w.download_button.text(), "下載")
        self.assertFalse(w.theme_toggle.isDark())
        self.assertFalse(w.download_button.isEnabled())         # no URL yet

    def test_switching_language_retranslates_everything_and_keeps_choices(self):
        w = self.window
        self.load_video()
        w.mode_combo.setCurrentIndex(w.mode_combo.findData("best"))
        w.quality_combo.setCurrentIndex(w.quality_combo.findData(1440))
        w.language_combo.setCurrentIndex(w.language_combo.findData("en"))
        self.assertEqual(w.download_button.text(), "Download")
        self.assertEqual(w.url_section.text(), "Video URL")
        self.assertEqual(w.mode_combo.currentData(), "best")
        self.assertEqual(w.quality_combo.currentData(), 1440)
        self.assertEqual(w.mode_combo.currentText(), "Best quality")
        self.assertEqual(w.settings.language, "en")
        self.assertTrue(self.saved.called)

    def test_quality_list_follows_the_video_and_the_mode(self):
        w = self.window
        heights = lambda: [w.quality_combo.itemData(i) for i in range(w.quality_combo.count())]
        self.assertEqual(heights(), [0, 1080, 720, 480, 360])                    # defaults before a video loads
        self.load_video()
        self.assertEqual(heights(), [0, 1080, 720, 480, 360, 240, 144])
        self.assertIn("1080p", w.hint.text())
        w.mode_combo.setCurrentIndex(w.mode_combo.findData("best"))
        self.assertEqual(heights(), [0, 2160, 1440, 1080, 720, 480, 360, 240, 144])
        w.quality_combo.setCurrentIndex(w.quality_combo.findData(2160))
        w.mode_combo.setCurrentIndex(w.mode_combo.findData("compat"))            # 2160 does not exist in H.264
        self.assertEqual(w.quality_combo.currentData(), 0)
        self.assertEqual(w._selected_height(), 0)

    def test_playlist_and_invalid_urls_cannot_be_downloaded(self):
        w = self.window
        w.url_edit.setText(PLAYLIST_URL)
        self.assertFalse(w.download_button.isEnabled())
        self.assertEqual(w.info_message.text(), tr("err.playlist"))
        w.url_edit.setText("not a url")
        self.assertFalse(w.download_button.isEnabled())
        w._submit_url()
        self.assertEqual(w.info_message.text(), tr("err.bad_url"))
        self.assertTrue(w.retry_button.isHidden())              # nothing was looked up, so nothing to retry
        w.url_edit.setText(VIDEO_URL)
        w._fetch_timer.stop()
        self.assertTrue(w.download_button.isEnabled())

    def test_failed_lookup_can_be_retried_by_link_or_enter(self):
        w = self.window
        w.url_edit.setText(VIDEO_URL)
        w._fetch_timer.stop()
        w._info_url = VIDEO_URL                                 # as if a lookup had been started
        self.assertTrue(w.retry_button.isHidden())
        w._on_info_failed(VIDEO_URL, "network", "timed out")
        self.assertEqual(w.info_message.text(), tr("err.network"))
        self.assertFalse(w.retry_button.isHidden())
        self.assertEqual(w.retry_button.text(), tr("info.retry"))
        with mock.patch.object(w, "_start_info") as start:
            w.retry_button.click()
            start.assert_called_once_with(VIDEO_URL)
            QTest.keyClick(w.url_edit, Qt.Key.Key_Return)       # Enter retries too
            self.assertEqual(start.call_count, 2)

    def test_enter_does_not_repeat_a_lookup_that_succeeded_or_is_running(self):
        w = self.window
        self.load_video()
        self.assertTrue(w.retry_button.isHidden())
        with mock.patch.object(w, "_start_info") as start:
            w._submit_url()
            start.assert_not_called()                           # already loaded
        w._info = None
        w._info_worker = mock.Mock()                            # a lookup in flight
        with mock.patch.object(w, "_start_info") as start:
            w._submit_url()
            w._retry_info()
            start.assert_not_called()
        w._info_worker = None

    def test_typing_a_new_url_starts_a_lookup_without_any_button(self):
        w = self.window
        self.assertFalse(hasattr(w, "fetch_button"))
        with mock.patch.object(w, "_start_info") as start:
            w.url_edit.setText(VIDEO_URL)
            start.assert_not_called()                           # waits for typing to pause
            QTest.qWait(w._fetch_timer.interval() + 150)
            start.assert_called_once_with(VIDEO_URL)

    def test_window_icon_comes_from_the_icon_file(self):
        from ytdownloader.core import paths
        self.assertTrue(paths.icon_path().is_file(), paths.icon_path())
        icon = self.window.windowIcon()
        self.assertFalse(icon.isNull())
        sizes = sorted(s.width() for s in icon.availableSizes())
        self.assertIn(16, sizes)
        self.assertIn(256, sizes)

    # -- start-up check for a newer yt-dlp ------------------------------------

    def test_newer_core_asks_and_updates_when_accepted(self):
        w = self.window
        w._core_version = "2026.10.26"
        with mock.patch.object(w, "_ask_core_update", return_value=True) as ask, \
                mock.patch.object(w, "_update_core_clicked") as update:
            w._on_startup_core_check("2026.10.26", "2026.11.23")
            ask.assert_called_once_with("2026.10.26", "2026.11.23")
            update.assert_called_once_with()

    def test_up_to_date_core_is_remembered_without_asking(self):
        w = self.window
        with mock.patch.object(w, "_ask_core_update") as ask:
            w._on_startup_core_check("2026.11.23", "2026.11.23")
            ask.assert_not_called()
        self.assertEqual((w._core_version, w._core_latest), ("2026.11.23", "2026.11.23"))
        self.assertEqual(w.core_label.fullText(), tr("core.version", v="2026.11.23"))

    def test_choosing_later_leaves_a_note_and_the_button_still_updates(self):
        w = self.window
        w._core_version = "2026.10.26"
        with mock.patch.object(w, "_ask_core_update", return_value=False), \
                mock.patch.object(w, "_update_core_clicked") as update:
            w._on_startup_core_check("2026.10.26", "2026.11.23")
            update.assert_not_called()
        self.assertEqual(w.core_label.fullText(), tr("core.version_new", v="2026.10.26", latest="2026.11.23"))
        self.assertTrue(w.core_button.isEnabled())

        worker = mock.MagicMock()
        with mock.patch.object(main_window, "CoreUpdateWorker", return_value=worker):
            w.core_button.click()                               # no restart needed
        worker.start.assert_called_once_with()
        self.assertEqual(w.core_label.fullText(), tr("core.checking"))

        from ytdownloader.core.updater import UpdateResult
        w._on_core_updated(UpdateResult("updated", "2026.10.26", "2026.11.23"))
        w._clear_footer_note()
        self.assertEqual(w.core_label.fullText(), tr("core.version", v="2026.11.23"))   # note is gone

    def test_no_prompt_while_busy_or_when_the_news_is_stale(self):
        w = self.window
        w._core_version = "2026.10.26"
        with mock.patch.object(w, "_ask_core_update") as ask:
            w._download = mock.Mock()                           # a download is running
            w._on_startup_core_check("2026.10.26", "2026.11.23")
            ask.assert_not_called()
            self.assertIn("2026.11.23", w.core_label.fullText())    # but the footer says so
            w._download = None

            w._core_latest = ""
            w._core_version = "2026.11.23"                      # updated by hand meanwhile
            w._on_startup_core_check("2026.10.26", "2026.11.23")
            ask.assert_not_called()
            self.assertEqual(w.core_label.fullText(), tr("core.version", v="2026.11.23"))

    def _answer_prompt_with(self, key):
        w = self.window
        real = w._core_update_box

        def build(current, latest):
            box, update = real(current, latest)
            box.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
            QTimer.singleShot(100, lambda: QTest.keyClick(box, key))
            QTimer.singleShot(4000, box.reject)                 # safety net so a failure cannot hang the suite
            return box, update

        started = time.monotonic()
        with mock.patch.object(w, "_core_update_box", side_effect=build):
            answer = w._ask_core_update("2026.10.26", "2026.11.23")
        self.assertLess(time.monotonic() - started, 3.0, "the key press did not close the dialog")
        return answer

    def test_prompt_escape_means_later_and_enter_means_update(self):
        self.assertFalse(self._answer_prompt_with(Qt.Key.Key_Escape))
        self.assertTrue(self._answer_prompt_with(Qt.Key.Key_Return))

    def test_prompt_wording(self):
        box, update = self.window._core_update_box("2026.10.26", "2026.11.23")
        self.addCleanup(box.deleteLater)
        self.assertIn("2026.11.23", box.text())
        self.assertIn("2026.10.26", box.text())
        self.assertEqual(update.text(), tr("coreupd.yes"))
        self.assertEqual(sorted(b.text() for b in box.buttons()), sorted([tr("coreupd.yes"), tr("coreupd.later")]))
        self.assertIs(box.defaultButton(), update)
        self.assertEqual(box.escapeButton().text(), tr("coreupd.later"))

    def test_startup_check_can_be_switched_off_in_settings(self):
        w = self.window
        with mock.patch.object(main_window, "CoreVersionWorker"):
            w.settings.check_core_update = False
            w.start_background_checks()
            self.check_cls.assert_not_called()
            w.settings.check_core_update = True
            w.start_background_checks()
            self.check_cls.assert_called_once()
            self.check_cls.return_value.checked.connect.assert_called_once_with(w._on_startup_core_check)

    def test_app_update_check_needs_a_repository_and_can_be_muted(self):
        w = self.window
        with mock.patch.object(main_window, "CoreVersionWorker"):
            with mock.patch.object(main_window, "APP_REPO", ""):
                w.start_background_checks()
            self.app_check_cls.assert_not_called()
            with mock.patch.object(main_window, "APP_REPO", "owner/name"):
                w.settings.check_app_update = False
                w.start_background_checks()
                self.app_check_cls.assert_not_called()
                w.settings.check_app_update = True
                w.start_background_checks()
            self.app_check_cls.assert_called_once_with(main_window.__version__, "owner/name", w)
            self.app_check_cls.return_value.found.connect.assert_called_once_with(w._on_app_update)

    def test_check_worker_reports_whenever_the_answer_is_known(self):
        from ytdownloader.core import updater
        from ytdownloader.ui.workers import CoreUpdateCheckWorker       # the real class, not the stub
        cases = [
            (updater.CoreUpdateInfo("2026.10.26", "2026.11.23"), [("2026.10.26", "2026.11.23")]),
            (updater.CoreUpdateInfo("2026.11.23", "2026.11.23"), [("2026.11.23", "2026.11.23")]),
            (None, []),                                         # could not find out: say nothing
        ]
        for info, expected in cases:
            worker = CoreUpdateCheckWorker()
            seen = []
            worker.checked.connect(lambda current, latest: seen.append((current, latest)))
            with mock.patch.object(updater, "check_core_update", return_value=info):
                worker.run()
            self.assertEqual(seen, expected, info)
        worker = CoreUpdateCheckWorker()
        with mock.patch.object(updater, "check_core_update", side_effect=RuntimeError("boom")):
            worker.run()                                        # must not raise

    # -- advice beside a failure ------------------------------------------------

    def fail_lookup(self, code, detail=""):
        w = self.window
        w.url_edit.setText(VIDEO_URL)
        w._fetch_timer.stop()
        w._info_url = VIDEO_URL
        w._on_info_failed(VIDEO_URL, code, detail)

    def test_failed_lookup_says_nothing_about_versions_until_someone_has_found_out(self):
        w = self.window
        w._core_version = "2026.10.26"
        self.fail_lookup("unknown", "boom")
        self.assertEqual(w.info_message.text(), tr("err.unknown", detail="boom"))
        self.assertTrue(w.info_update_button.isHidden())
        # ...but it goes and finds out, quietly.
        self.check_cls.assert_called_once()
        self.check_cls.return_value.checked.connect.assert_called_once_with(w._on_quiet_core_check)

    def test_failed_lookup_with_a_newer_core_recommends_updating(self):
        w = self.window
        w._core_version = "2026.10.26"
        self.fail_lookup("unknown", "boom")
        with mock.patch.object(w, "_ask_core_update") as ask:
            w._on_quiet_core_check("2026.10.26", "2026.11.23")
            ask.assert_not_called()                             # inline only, never a dialog
        advice = tr("advice.update", current="2026.10.26", latest="2026.11.23")
        self.assertIn("不是最新版", advice)
        self.assertEqual(w.info_message.text(), tr("err.unknown", detail="boom") + "\n" + advice)
        self.assertFalse(w.info_update_button.isHidden())
        self.assertFalse(w.retry_button.isHidden())
        self.assertIn("2026.11.23", w.core_label.fullText())

        w.language_combo.setCurrentIndex(w.language_combo.findData("en"))   # follows the language
        self.assertIn("not the latest", w.info_message.text())
        self.assertEqual(w.info_update_button.text(), "Update core now")
        w.language_combo.setCurrentIndex(w.language_combo.findData("zh_TW"))

        worker = mock.MagicMock()
        with mock.patch.object(main_window, "CoreUpdateWorker", return_value=worker):
            w.info_update_button.click()
        worker.start.assert_called_once_with()
        self.assertFalse(w.info_update_button.isEnabled())      # no double start

        from ytdownloader.core.updater import UpdateResult
        with mock.patch.object(w, "_start_info") as start:
            w._on_core_updated(UpdateResult("updated", "2026.10.26", "2026.11.23"))
            start.assert_called_once_with(VIDEO_URL)            # the failed lookup is tried again

    def test_advice_when_the_core_is_already_the_latest(self):
        w = self.window
        w._core_version = w._core_latest = "2026.11.23"
        w._core_checked_at = time.monotonic()                   # confirmed a moment ago
        self.fail_lookup("extraction")
        self.assertEqual(w.info_message.text(), tr("err.extraction") + "\n" + tr("advice.latest"))
        self.assertTrue(w.info_update_button.isHidden())
        self.fail_lookup("unknown", "boom")                     # cause unclear: no claim either way
        self.assertEqual(w.info_message.text(), tr("err.unknown", detail="boom"))
        self.check_cls.assert_not_called()                      # just confirmed, nothing to look up

    def test_an_old_up_to_date_answer_is_not_repeated_but_looked_up_again(self):
        # The app was opened long ago; a fixed yt-dlp may have been released since.
        w = self.window
        w._core_version = w._core_latest = "2026.10.26"
        w._core_checked_at = time.monotonic() - main_window.CORE_ANSWER_LIFETIME - 5
        self.fail_lookup("extraction")
        self.assertEqual(w.info_message.text(), tr("err.extraction"))       # no "already the latest" claim
        self.check_cls.assert_called_once()
        self.check_cls.return_value.checked.connect.assert_called_once_with(w._on_quiet_core_check)

        w._on_quiet_core_check("2026.10.26", "2026.11.23")                  # and indeed there is a newer one
        self.assertIn(tr("advice.update", current="2026.10.26", latest="2026.11.23"), w.info_message.text())
        self.assertFalse(w.info_update_button.isHidden())

    def test_a_known_newer_core_is_not_looked_up_again_on_every_failure(self):
        w = self.window
        w._core_version, w._core_latest = "2026.10.26", "2026.11.23"
        w._core_checked_at = time.monotonic() - main_window.CORE_ANSWER_LIFETIME - 5
        for _ in range(3):
            self.fail_lookup("unknown", "boom")
        self.check_cls.assert_not_called()
        self.assertFalse(w.info_update_button.isHidden())

    def test_closing_during_a_core_update_cancels_it_and_waits(self):
        w = self.window
        update = mock.Mock()
        w._core_update = update
        self.assertTrue(w.close())
        update.cancel.assert_called_once_with()
        update.wait.assert_called_once()
        self.assertGreaterEqual(update.wait.call_args.args[0], 60000)       # long enough for a swap to finish

    def test_failures_a_new_core_cannot_fix_get_no_advice(self):
        w = self.window
        w._core_version, w._core_latest = "2026.10.26", "2026.11.23"
        for code in ("network", "private", "unavailable", "live", "members_only", "rate_limited"):
            self.fail_lookup(code)
            self.assertEqual(w.info_message.text(), tr(f"err.{code}"), code)
            self.assertTrue(w.info_update_button.isHidden(), code)
        w._core_latest = ""
        self.fail_lookup("network")
        self.check_cls.assert_not_called()                      # and no lookup is made for them
        for code in ("disk_full", "permission", "cancelled"):
            w._on_download_done(DownloadResult("error", error_code=code))
            self.assertTrue(w.status_update_button.isHidden(), code)
        self.check_cls.assert_not_called()

    def test_failed_download_with_a_newer_core_recommends_updating_but_is_not_restarted(self):
        w = self.window
        self.load_video()
        w._core_version, w._core_latest = "2026.10.26", "2026.11.23"
        w._on_download_done(DownloadResult("error", error_code="forbidden", error_text="HTTP Error 403"))
        advice = tr("advice.update", current="2026.10.26", latest="2026.11.23")
        self.assertEqual(w.status_label.text(), f"{tr('err.forbidden')} {advice}")
        self.assertFalse(w.status_update_button.isHidden())

        worker = mock.MagicMock()
        with mock.patch.object(main_window, "CoreUpdateWorker", return_value=worker):
            w.status_update_button.click()
        worker.start.assert_called_once_with()

        from ytdownloader.core.updater import UpdateResult
        with mock.patch.object(main_window, "DownloadWorker") as download, mock.patch.object(w, "_start_info") as start:
            w._on_core_updated(UpdateResult("updated", "2026.10.26", "2026.11.23"))
            download.assert_not_called()
            start.assert_not_called()                           # the video is already loaded
        self.assertEqual(w.status_label.text(), tr("status.ready"))     # the old core's error is cleared
        self.assertTrue(w.status_update_button.isHidden())
        self.assertTrue(w.download_button.isEnabled())

    def test_a_failed_update_keeps_the_advice_and_does_not_retry(self):
        w = self.window
        w._core_version, w._core_latest = "2026.10.26", "2026.11.23"
        self.fail_lookup("unknown", "boom")
        w._core_update = mock.Mock()
        with mock.patch.object(w, "_start_info") as start:
            w._on_core_failed("network")
            start.assert_not_called()
        self.assertIn(tr("advice.update", current="2026.10.26", latest="2026.11.23"), w.info_message.text())
        self.assertFalse(w.info_update_button.isHidden())
        self.assertTrue(w.info_update_button.isEnabled())       # can try again

    def test_lookups_wait_while_the_core_is_being_replaced(self):
        w = self.window
        from ytdownloader.core.updater import UpdateResult
        w._core_update = mock.Mock()                            # an update is running
        with mock.patch.object(w, "_start_info") as start:
            w.url_edit.setText(VIDEO_URL)
            w._submit_url()
            start.assert_not_called()
            self.assertEqual(w.info_message.text(), tr("info.loading"))
            w._on_core_updated(UpdateResult("current", "2026.11.23", "2026.11.23"))
            start.assert_called_once_with(VIDEO_URL)            # resumes when the swap is over

    def test_starting_an_update_cancels_a_lookup_in_flight_and_resumes_it_afterwards(self):
        w = self.window
        w.url_edit.setText(VIDEO_URL)
        w._fetch_timer.stop()
        lookup = mock.Mock()
        w._info_url, w._info_worker = VIDEO_URL, lookup
        with mock.patch.object(main_window, "CoreUpdateWorker", return_value=mock.MagicMock()):
            w.core_button.click()
        lookup.cancel.assert_called_once_with()
        with mock.patch.object(w, "_start_info") as start:
            w._on_core_failed("network")                        # whatever the outcome, the lookup comes back
            start.assert_called_once_with(VIDEO_URL)

    def test_closing_hides_the_window_at_once_and_waits_for_background_threads(self):
        from PySide6.QtCore import QThread

        class Slow(QThread):
            def run(self):
                self.msleep(700)

        w = self.window
        thread = Slow(w)
        w._track(thread)
        thread.start()
        self.assertTrue(w.close())
        self.assertTrue(w.isHidden())
        self.assertTrue(thread.isFinished())

    def test_every_drop_down_list_shows_all_of_its_rows(self):
        # Opens each list for real (it flashes on screen for a moment): the language selector's
        # list once came out one row short, with scroll arrows, and no screenshot had caught it.
        from PySide6.QtWidgets import QComboBox, QStyledItemDelegate
        w = self.window
        self.load_video()
        combos = {
            "language": w.language_combo, "mode": w.mode_combo, "quality": w.quality_combo,
            "audio format": w.audio_format_combo, "bitrate": w.bitrate_combo,
        }
        self.assertEqual(set(combos.values()), set(w.findChildren(QComboBox)))      # none forgotten
        for name, combo in combos.items():
            w.option_pages.setCurrentIndex(1 if name in ("audio format", "bitrate") else 0)
            QApplication.processEvents()
            self.assertIsInstance(combo.itemDelegate(), QStyledItemDelegate, name)
            combo.showPopup()
            QApplication.processEvents()
            try:
                view = combo.view()
                rows = [view.visualRect(view.model().index(i, 0)) for i in range(combo.count())]
                port = view.viewport().rect()
                self.assertGreaterEqual(len(rows), 2, name)
                for index, rect in enumerate(rows):
                    self.assertTrue(port.contains(rect), f"{name}: row {index} {rect} is not fully inside {port}")
                self.assertGreaterEqual(rows[0].height(), 24, name)                 # not cramped
                self.assertGreaterEqual(view.window().geometry().top(),
                                        combo.mapToGlobal(combo.rect().bottomLeft()).y() - 2, name)  # drops below
            finally:
                combo.hidePopup()

    def test_mouse_clicks_do_not_leave_focus_on_buttons(self):
        from PySide6.QtWidgets import QPushButton
        w = self.window
        buttons = w.findChildren(QPushButton)
        self.assertGreaterEqual(len(buttons), 10)
        for button in buttons:
            # Reachable with Tab (so the focus frame still serves keyboard users),
            # but a click does not move focus there and leave the frame behind.
            self.assertEqual(button.focusPolicy(), Qt.FocusPolicy.TabFocus, button.objectName() or button.text())
        self.assertIn(w.show_button, buttons)

    def _gaps(self):
        """Vertical distance from each field label to the control it names, in pixels."""
        w = self.window
        pairs = [(w.mode_label, w.mode_combo), (w.quality_label, w.quality_combo)]
        if w.option_pages.currentIndex() == 1:
            pairs = [(w.audio_format_label, w.audio_format_combo), (w.bitrate_label, w.bitrate_combo)]
        return [field.geometry().top() - label.geometry().bottom() for label, field in pairs]

    def _in_column(self, widget):
        """Geometry of a widget in the content column's coordinates."""
        from PySide6.QtCore import QPoint, QRect
        return QRect(widget.mapTo(self.window.column, QPoint(0, 0)), widget.size())

    def test_small_window_is_one_column_and_wide_window_is_two(self):
        w = self.window
        self.load_video()
        QTest.qWait(30)

        # Small: stacked, small picture beside the title, spare height below the content.
        self.assertFalse(w._wide)
        source, side = self._in_column(w.source_card), self._in_column(w.side)
        self.assertGreater(side.top(), source.bottom())
        self.assertEqual(abs(side.left() - source.left()), 0)
        self.assertEqual((w.thumb.width(), w.thumb.height()), (main_window.THUMB_W, main_window.THUMB_H))
        self.assertGreater(self._in_column(w.video_title).left(), self._in_column(w.thumb).right())
        small_gaps = {0: self._gaps()}
        w.audio_button.click()
        QTest.qWait(30)
        small_gaps[1] = self._gaps()

        # Wide: about a maximised window.
        w.resize(2000, 1075)
        QTest.qWait(60)
        self.assertTrue(w._wide)
        self.assertEqual(w.column.width(), main_window.CONTENT_MAX_WIDTH)
        left = w.column.geometry().left()
        right = w.centralWidget().width() - w.column.geometry().right() - 1
        self.assertLessEqual(abs(left - right), 1, (left, right))          # centred
        source, side = self._in_column(w.source_card), self._in_column(w.side)
        self.assertGreater(side.left(), source.right())                    # side by side
        self.assertEqual(source.top(), side.top())
        self.assertLessEqual(abs(source.bottom() - side.bottom()), 1)      # same height
        self.assertGreater(source.width(), side.width())                   # the preview side is the wider one
        self.assertGreater(source.height(), 700)                           # they use the window's height
        # A large 16:9 preview above the title.
        picture = w.thumb.pictureRect()
        self.assertGreater(picture.width(), 600)
        self.assertAlmostEqual(picture.width() / picture.height(), 16 / 9, places=2)
        self.assertGreater(self._in_column(w.video_title).top(), self._in_column(w.thumb).top() + picture.height() - 2)
        self.assertLess(self._in_column(w.video_title).top() - (self._in_column(w.thumb).top() + picture.height()), 40)
        # Options at the top of the right column, download controls at its bottom.
        download = self._in_column(w.download_button)
        self.assertLess(side.bottom() - download.bottom(), 4)
        self.assertGreater(download.top(), self._in_column(w.output_edit).bottom() + 100)
        # Labels still sit right above the controls they name.
        self.assertEqual(self._gaps(), small_gaps[1])
        w.video_button.click()
        QTest.qWait(30)
        self.assertEqual(self._gaps(), small_gaps[0])
        for gap in small_gaps[0] + small_gaps[1]:
            self.assertLess(gap, 12)

        # A wide but short window: the preview shrinks instead of pushing things off screen.
        w.resize(1300, 560)
        QTest.qWait(60)
        self.assertTrue(w._wide)
        self.assertLessEqual(w.height(), 640)                              # the window did not grow itself
        self.assertLessEqual(self._in_column(w.download_button).bottom(), w.column.height())

        # And back to a small window: one column again, exactly as before.
        w.resize(640, 700)
        QTest.qWait(60)
        self.assertFalse(w._wide)
        source, side = self._in_column(w.source_card), self._in_column(w.side)
        self.assertGreater(side.top(), source.bottom())
        self.assertEqual((w.thumb.width(), w.thumb.height()), (main_window.THUMB_W, main_window.THUMB_H))
        self.assertEqual(self._gaps(), small_gaps[0])

    def test_layout_switches_exactly_at_the_breakpoint(self):
        w = self.window
        w.resize(main_window.WIDE_LAYOUT_FROM - 1, 700)
        QTest.qWait(30)
        self.assertFalse(w._wide)
        w.resize(main_window.WIDE_LAYOUT_FROM, 700)
        QTest.qWait(30)
        self.assertTrue(w._wide)

    def test_thumbnail_tries_big_pictures_first_and_falls_back(self):
        from ytdownloader.ui.workers import ThumbnailWorker
        self.assertEqual([u.rsplit("/", 1)[1] for u in self.info.thumbnail_urls],
                         ["maxresdefault.jpg", "hq720.jpg", "mqdefault.jpg"])
        self.assertEqual(self.info.thumbnail_urls[-1], self.info.thumbnail_url)

        tried, seen = [], []

        def fake_fetch(url):
            tried.append(url.rsplit("/", 1)[1])
            return b"picture" if url.endswith("hq720.jpg") else None       # the largest does not exist

        worker = ThumbnailWorker(self.info.video_id, self.info.thumbnail_urls)
        worker.loaded.connect(lambda video_id, data: seen.append((video_id, data)))
        with mock.patch.object(ThumbnailWorker, "fetch", side_effect=fake_fetch):
            worker.run()
        self.assertEqual(tried, ["maxresdefault.jpg", "hq720.jpg"])        # stops at the first that works
        self.assertEqual(seen, [(self.info.video_id, b"picture")])
        self.assertIsNone(ThumbnailWorker.fetch("https://example.com/x.jpg"))   # other hosts are never fetched
        self.assertIsNone(ThumbnailWorker.fetch("http://i.ytimg.com/vi/x/mqdefault.jpg"))

    def test_picture_of_a_video_no_longer_shown_is_ignored(self):
        from PySide6.QtGui import QPixmap
        from PySide6.QtCore import QBuffer, QIODevice
        w = self.window
        self.load_video()
        pixmap = QPixmap(320, 180)
        pixmap.fill(Qt.GlobalColor.darkCyan)
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        pixmap.save(buffer, "PNG")
        data = bytes(buffer.data())
        w._on_thumbnail("someOtherVid", data)
        self.assertIsNone(w.thumb.pixmap())
        w._on_thumbnail(self.info.video_id, data)
        self.assertIsNotNone(w.thumb.pixmap())
        w.url_edit.setText("")                                  # clearing the URL clears the picture
        self.assertIsNone(w.thumb.pixmap())

    def test_audio_options(self):
        w = self.window
        w.audio_button.click()
        self.assertEqual(w.settings.kind, "audio")
        self.assertEqual(w.option_pages.currentIndex(), 1)
        self.assertTrue(w.bitrate_combo.isEnabled())
        w.audio_format_combo.setCurrentIndex(w.audio_format_combo.findData("opus"))
        self.assertFalse(w.bitrate_combo.isEnabled())           # bitrate only applies to MP3
        self.assertEqual(w.hint.text(), tr("hint.original"))

    def test_download_lifecycle_updates_controls_and_status(self):
        w = self.window
        self.load_video()
        w._download = mock.Mock()                               # stand in for a running worker
        w._refresh_enabled()
        self.assertEqual(w.download_button.text(), tr("act.cancel"))
        self.assertFalse(w.url_edit.isEnabled())
        self.assertFalse(w.core_button.isEnabled())             # no core update during a download
        w._on_progress(ProgressState("downloading", 0.5, 1, 2, 2 * 1024 * 1024, 65))
        self.assertEqual(w.progress_bar.value(), 500)
        self.assertIn("1/2", w.status_label.text())
        self.assertIn("2.0 MB/s", w.status_label.text())
        self.assertIn("1:05", w.status_label.text())
        w._on_progress(ProgressState("merging", 0.97))
        self.assertEqual(w.status_label.text(), tr("status.merging"))

        w._on_download_done(DownloadResult("ok", filepath=r"D:\out\video.mp4"))
        self.assertEqual(w.download_button.text(), tr("act.download"))
        self.assertTrue(w.url_edit.isEnabled())
        self.assertEqual(w.progress_bar.value(), main_window.PROGRESS_STEPS)
        self.assertIn("video.mp4", w.status_label.text())
        self.assertFalse(w.show_button.isHidden())

        w._on_download_done(DownloadResult("error", error_code="forbidden", error_text="HTTP Error 403"))
        self.assertEqual(w.status_label.text(), tr("err.forbidden"))
        self.assertEqual(w.status_label.property("tone"), "error")
        self.assertTrue(w.show_button.isHidden())
        self.assertEqual(w.progress_bar.value(), 0)

        w._on_download_done(DownloadResult("error", error_code="unknown", error_text="strange failure"))
        self.assertIn("strange failure", w.status_label.text())

    def test_theme_toggle_slides_and_switches_the_theme(self):
        w = self.window
        toggle = w.theme_toggle
        self.assertEqual(toggle.position, 0.0)
        self.assertIn(theme.LIGHT["bg"], self.app.styleSheet())
        # A real click with the real stylesheet swap: the slide must still animate,
        # not jump, while the whole window is being restyled.
        QTest.mouseClick(toggle, Qt.MouseButton.LeftButton)
        self.assertTrue(toggle.isDark())
        self.assertEqual(w.settings.theme, "dark")
        self.assertIn(theme.DARK["bg"], self.app.styleSheet())
        self.assertNotIn(theme.LIGHT["bg"], self.app.styleSheet())
        seen = []
        for _ in range(12):
            QTest.qWait(20)
            seen.append(toggle.position)
        between = [p for p in seen if 0.0 < p < 1.0]
        self.assertGreaterEqual(len(between), 3, seen)          # several intermediate frames
        self.assertEqual(seen, sorted(seen), seen)              # and only ever forwards
        QTest.qWait(300)
        self.assertEqual(toggle.position, 1.0)
        self.assertEqual(toggle.toolTip(), tr("theme.to_light"))
        QTest.keyClick(toggle, Qt.Key.Key_Space)                # keyboard works too
        self.assertFalse(toggle.isDark())
        self.assertIn(theme.LIGHT["bg"], self.app.styleSheet())

    def test_toggle_paints_at_every_position(self):
        toggle = ThemeToggle()
        toggle.resize(toggle.sizeHint())
        for position in (0.0, 0.3, 0.5, 0.7, 1.0):
            toggle._set_position(position)
            self.assertFalse(toggle.grab().isNull())


if __name__ == "__main__":
    unittest.main()
