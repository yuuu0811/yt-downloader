"""Render the main window to PNG files without showing it on screen.

    .venv\\Scripts\\python.exe -m tests.render_ui <output folder>

Produces both themes in both languages, a download in progress, an error
state, and several frames of the theme switch mid-slide. Uses a throwaway
settings object, so the real settings file is never read or written.
"""

import json
import sys
from pathlib import Path
from unittest import mock

from PySide6.QtCore import QPoint, QSize, Qt
from PySide6.QtGui import QColor, QImageReader, QPainter, QPixmap, QPolygon, QRegion
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from ytdownloader.app import create_app, create_window
from ytdownloader.core import paths
from ytdownloader.core import settings as settings_store
from ytdownloader.core.formats import parse_info
from ytdownloader.core.settings import Settings
from ytdownloader.core.ytdlp import DownloadResult, ProgressState
from ytdownloader.i18n import set_language
from ytdownloader.ui import main_window, theme
from ytdownloader.ui.toggle import ThemeToggle

FIXTURE = Path(__file__).parent / "fixtures" / "info_4k.json"
URL = "https://www.youtube.com/watch?v=C5wo01koSfc"
# Wide enough for two columns, and exactly as tall as the single-column README pictures.
README_WIDE_SIZE = QSize(1080, 673)


def fake_thumbnail() -> QPixmap:
    """A stand-in 1280x720 picture, so no real video artwork is needed for the renders."""
    pixmap = QPixmap(1280, 720)
    pixmap.fill(QColor("#5B7FA6"))
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#E9EEF5"))
    painter.drawEllipse(860, 120, 184, 184)
    painter.setBrush(QColor("#35506E"))
    painter.drawPolygon(QPolygon([QPoint(0, 720), QPoint(360, 280), QPoint(600, 500), QPoint(840, 340), QPoint(1280, 720)]))
    painter.end()
    return pixmap


def grab(widget, path: Path) -> None:
    QApplication.processEvents()
    widget.grab().save(str(path))
    print("wrote", path.name, f"{widget.width()}x{widget.height()}")


def build(app, language: str, active_theme: str, **settings_kw):
    settings = Settings(output_dir=r"D:\Downloads\YouTube", theme=active_theme, language=language, **settings_kw)
    window = create_window(app, settings)
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    window.show()
    QApplication.processEvents()
    return window


def main(out_dir: str) -> None:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    info = parse_info(json.loads(FIXTURE.read_text(encoding="utf-8")))
    app = create_app([])

    # Never touch the real settings file, and never let a rendered failure go and ask GitHub.
    with mock.patch.object(settings_store, "save"), mock.patch.object(main_window, "CoreUpdateCheckWorker"):
        # 1. Empty window, light, Traditional Chinese
        window = build(app, "zh_TW", "light")
        grab(window, out / "01_light_zh_empty.png")

        # 2. Video loaded, mid-download
        window.url_edit.setText(URL)
        window._fetch_timer.stop()
        window._info_url = URL
        window._on_info_ok(URL, info)
        window.thumb.setPixmap(fake_thumbnail())
        window._core_version = "2026.11.23"
        window._render_footer()
        window._download = object()                    # pretend a download is running
        window._refresh_enabled()
        window._on_progress(ProgressState("downloading", 0.42, 1, 2, 3.4 * 1024 * 1024, 37))
        grab(window, out / "02_light_zh_downloading.png")

        # 3. Finished
        window._on_download_done(DownloadResult("ok", filepath=r"D:\Downloads\YouTube\4K 空拍台灣百岳 Drone footage.mp4"))
        grab(window, out / "03_light_zh_done.png")

        # 4. Same window switched to dark + English at runtime
        window.theme_toggle.setDark(True, animate=False)
        window._on_theme_toggled(True)
        window.language_combo.setCurrentIndex(window.language_combo.findData("en"))
        grab(window, out / "04_dark_en_done.png")

        # 5. Dark, English, audio options, error state
        window.audio_button.click()
        window._on_download_done(DownloadResult("error", error_code="forbidden", error_text="HTTP Error 403"))
        grab(window, out / "05_dark_en_audio_error.png")

        # 6. Dark, Chinese, best-quality mode with the app-update banner
        window.video_button.click()
        window.language_combo.setCurrentIndex(window.language_combo.findData("zh_TW"))
        window.mode_combo.setCurrentIndex(window.mode_combo.findData("best"))
        window._on_app_update("v0.2.0", "https://github.com/example/example/releases/tag/v0.2.0")
        window._set_status("status.ready")
        grab(window, out / "06_dark_zh_best_banner.png")
        window.close()

        # 7. Light English, playlist URL refused
        window = build(app, "en", "light")
        window.url_edit.setText("https://www.youtube.com/playlist?list=PL123")
        window._fetch_timer.stop()
        window._core_version = "2026.11.23"
        window._render_footer()
        grab(window, out / "07_light_en_playlist_error.png")

        # 10. A lookup that failed (retry link), with a newer core noted in the footer
        window.url_edit.setText(URL)
        window._fetch_timer.stop()
        window._info_url = URL
        window._on_info_failed(URL, "network", "timed out")
        window._core_version = "2026.10.26"
        window._core_latest = "2026.11.23"
        window._render_footer()
        grab(window, out / "10_light_en_retry_and_core_note.png")
        window.language_combo.setCurrentIndex(window.language_combo.findData("zh_TW"))
        grab(window, out / "11_light_zh_retry_and_core_note.png")

        # 12-15. The start-up "newer yt-dlp" prompt in both themes and languages
        for index, (name, lang) in enumerate((("light", "zh_TW"), ("light", "en"), ("dark", "zh_TW"), ("dark", "en"))):
            theme.apply(app, name)
            window.language_combo.setCurrentIndex(window.language_combo.findData(lang))
            box, _ = window._core_update_box("2026.10.26", "2026.11.23")
            box.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
            box.show()
            grab(box, out / f"{12 + index}_prompt_{name}_{lang}.png")
            box.close()
            box.deleteLater()
        window.close()

        # 21-24. Wide windows use two columns: source and a large preview left, options and download right
        window = build(app, "zh_TW", "dark", kind="audio")
        window.url_edit.setText(URL)
        window._fetch_timer.stop()
        window._info_url = URL
        window._on_info_ok(URL, info)
        window.thumb.setPixmap(fake_thumbnail())
        window._core_version = "2026.11.23"
        window._render_footer()
        window._on_download_done(DownloadResult("ok", filepath=r"D:\Downloads\YouTube\example.mp3"))
        window.resize(2000, 1075)
        grab(window, out / "21_maximised_dark_zh_audio.png")
        window.video_button.click()
        window.resize(1280, 800)
        grab(window, out / "22_wide_dark_zh_video.png")
        window.theme_toggle.setDark(False, animate=False)
        window._on_theme_toggled(False)
        window.language_combo.setCurrentIndex(window.language_combo.findData("en"))
        window.url_edit.setText("")
        window.resize(1280, 800)
        grab(window, out / "23_wide_light_en_empty.png")
        window.url_edit.setText(URL)
        window._fetch_timer.stop()
        window._info_url = URL
        window._core_latest = "2026.12.01"
        window._on_info_failed(URL, "unknown", "yt-dlp: error: no such option: --js-runtimes")
        window.resize(1000, 620)
        grab(window, out / "24_wide_light_en_error_just_past_breakpoint.png")
        window.close()

        # 17-20. "Your core is not the latest" beside a failure, at the narrowest window width
        for index, lang in enumerate(("zh_TW", "en")):
            window = build(app, lang, "light")
            window.resize(window.minimumWidth(), window.height())
            window._core_version, window._core_latest = "2026.10.26", "2026.11.23"
            window._render_footer()
            window.url_edit.setText(URL)
            window._fetch_timer.stop()
            window._info_url = URL
            window._on_info_failed(URL, "unknown", "yt-dlp: error: no such option: --js-runtimes")
            grab(window, out / f"{17 + index * 2}_advice_lookup_{lang}_narrow.png")
            window._on_info_ok(URL, info)
            window._on_download_done(DownloadResult("error", error_code="forbidden", error_text="HTTP Error 403"))
            grab(window, out / f"{18 + index * 2}_advice_download_{lang}_narrow.png")
            window.close()

        # 31-32. The README pictures of the two-column layout. They show the same states as
        # 04 and 02 and are rendered at the same height, so each pair sits side by side.
        for name, lang, active_theme, done in (("31_readme_wide_dark_en_done", "en", "dark", True),
                                               ("32_readme_wide_light_zh_downloading", "zh_TW", "light", False)):
            window = build(app, lang, active_theme)
            window.url_edit.setText(URL)
            window._fetch_timer.stop()
            window._info_url = URL
            window._on_info_ok(URL, info)
            window.thumb.setPixmap(fake_thumbnail())
            window._core_version = "2026.11.23"
            window._render_footer()
            if done:
                window._on_download_done(
                    DownloadResult("ok", filepath=r"D:\Downloads\YouTube\4K 空拍台灣百岳 Drone footage.mp4"))
            else:
                window._download = object()                # pretend a download is running
                window._refresh_enabled()
                window._on_progress(ProgressState("downloading", 0.42, 1, 2, 3.4 * 1024 * 1024, 37))
            window.resize(README_WIDE_SIZE)
            QTest.qWait(400)                               # let the clear button finish fading in
            grab(window, out / f"{name}.png")
            window._download = None
            window.close()

    # 30. The app icon as a PNG, for the top of the README (GitHub does not show .ico files)
    reader = QImageReader(str(paths.icon_path()))
    largest = max(range(reader.imageCount()), key=lambda i: (reader.jumpToImage(i), reader.size().width())[1])
    reader.jumpToImage(largest)
    reader.read().save(str(out / "30_readme_icon.png"))
    print("wrote", "30_readme_icon.png", f"{reader.size().width()}x{reader.size().height()}")

    # 8. The toggle on its own, enlarged, at several points of the slide
    set_language("en")
    for name in ("light", "dark"):
        theme.apply(app, name)
        strip = QPixmap(5 * 150, 90)
        strip.fill(QColor(theme.colors(name)["bg"]))
        painter = QPainter(strip)
        for index, position in enumerate((0.0, 0.25, 0.5, 0.75, 1.0)):
            toggle = ThemeToggle()
            toggle.resize(toggle.sizeHint())
            toggle._set_position(position)
            painter.save()
            painter.translate(index * 150 + 21, 17)
            painter.scale(2.0, 2.0)
            toggle.render(painter, QPoint(0, 0), QRegion(), QWidget.RenderFlag.DrawChildren)
            painter.restore()
        painter.end()
        strip.save(str(out / f"08_toggle_frames_{name}.png"))
        print("wrote", f"08_toggle_frames_{name}.png")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "_out/ui")

