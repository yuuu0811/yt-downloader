"""The main (and only) window."""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

from PySide6.QtCore import QRectF, QSize, QStandardPaths, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QIcon, QPainter, QPainterPath, QPalette, QPixmap
from PySide6.QtWidgets import (
    QApplication, QBoxLayout, QButtonGroup, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QMainWindow, QMessageBox, QProgressBar, QPushButton, QSizePolicy, QStackedWidget, QStyledItemDelegate,
    QVBoxLayout, QWidget,
)

from .. import APP_NAME, APP_REPO, __version__
from ..core import paths, settings as settings_store
from ..core.updater import is_newer
from ..core.formats import DownloadRequest, VideoInfo, classify_url, format_duration, normalise_url
from ..core.settings import AUDIO_FORMATS, MP3_BITRATES, Settings
from ..core.ytdlp import CORE_MAY_FIX, CORE_SIDE, DownloadResult, ProgressState
from ..i18n import LANGUAGES, TABLES, language, set_language, tr
from . import theme
from .toggle import ThemeToggle
from .workers import (
    AppUpdateWorker, CoreUpdateCheckWorker, CoreUpdateWorker, CoreVersionWorker, DownloadWorker, InfoWorker,
    ThumbnailWorker,
)

THUMB_W, THUMB_H = 128, 72
# Offered before a video's real format list is known.
DEFAULT_HEIGHTS = {"compat": (1080, 720, 480, 360), "best": (2160, 1440, 1080, 720, 480, 360)}
PROGRESS_STEPS = 1000
# From this window width up, the content is laid out in two columns: the source and a large
# preview on the left, the options and the download controls on the right (pixels).
WIDE_LAYOUT_FROM = 980
# The content never gets wider than this, however large the window (pixels).
CONTENT_MAX_WIDTH = 1600
QWIDGETSIZE_MAX = 16777215
# How long "your core is the latest" stays believable before it is looked up again (seconds).
CORE_ANSWER_LIFETIME = 15 * 60


def format_speed(bytes_per_second: float | None) -> str:
    if not bytes_per_second or bytes_per_second <= 0:
        return ""
    value = float(bytes_per_second)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.0f} {unit}/s" if unit in ("B", "KB") else f"{value:.1f} {unit}/s"
        value /= 1024
    return ""


def shorten_middle(text: str, limit: int = 44) -> str:
    """Shorten a long file name in the middle so both its start and its extension stay visible."""
    if len(text) <= limit:
        return text
    keep = limit - 1
    head = keep * 2 // 3
    return f"{text[:head]}…{text[-(keep - head):]}"


def make_app_icon() -> QIcon:
    """The window icon, read from the same .ico file the exe is built with."""
    path = paths.icon_path()
    return QIcon(str(path)) if path.is_file() else QIcon()


class ThumbnailView(QWidget):
    """The video's picture, drawn 16:9 with rounded corners at whatever size it is given.

    Two modes: a small fixed tile beside the title (single-column layout), and a
    fluid preview as wide as its card (two-column layout). The source image is
    kept and rescaled on every paint, so the same picture serves both.
    """

    RATIO = 16 / 9

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._pixmap: QPixmap | None = None
        self._fluid = False
        self.setFluid(False)

    def setPixmap(self, pixmap: QPixmap | None) -> None:
        self._pixmap = pixmap if pixmap is not None and not pixmap.isNull() else None
        self.update()

    def pixmap(self) -> QPixmap | None:
        return self._pixmap

    def clear(self) -> None:
        self.setPixmap(None)

    def isFluid(self) -> bool:
        return self._fluid

    def setFluid(self, fluid: bool) -> None:
        self._fluid = fluid
        if fluid:
            self.setMinimumSize(160, 90)
            self.setMaximumSize(QWIDGETSIZE_MAX, QWIDGETSIZE_MAX)
            policy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        else:
            self.setFixedSize(THUMB_W, THUMB_H)
            policy = QSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        policy.setHeightForWidth(fluid)
        self.setSizePolicy(policy)
        self.updateGeometry()
        self.update()

    def hasHeightForWidth(self) -> bool:
        return self._fluid

    def heightForWidth(self, width: int) -> int:
        return round(width / self.RATIO)

    def sizeHint(self) -> QSize:
        return QSize(320, 180) if self._fluid else QSize(THUMB_W, THUMB_H)

    def pictureRect(self) -> QRectF:
        """The largest 16:9 box that fits, centred sideways and resting at the top."""
        width, height = float(self.width()), float(self.height())
        box_width = min(width, height * self.RATIO)
        return QRectF((width - box_width) / 2, 0.0, box_width, box_width / self.RATIO)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        box = self.pictureRect()
        radius = 8.0 if box.width() < 300 else 12.0
        clip = QPainterPath()
        clip.addRoundedRect(box, radius, radius)
        painter.setClipPath(clip)
        painter.fillRect(box, self.palette().color(QPalette.ColorRole.AlternateBase))
        if self._pixmap is None:
            return
        # Fill the box and crop the overflow, so a 4:3 picture loses its bars rather than its width.
        source = QRectF(self._pixmap.rect())
        if source.width() / source.height() > self.RATIO:
            crop = source.height() * self.RATIO
            source = QRectF((source.width() - crop) / 2, 0, crop, source.height())
        else:
            crop = source.width() / self.RATIO
            source = QRectF(0, (source.height() - crop) / 2, source.width(), crop)
        painter.drawPixmap(box, self._pixmap, source)


class ElidedLabel(QLabel):
    """A single-line label that shortens its text with an ellipsis instead of widening the window."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._full = ""
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(40)

    def setFullText(self, text: str) -> None:
        self._full = text
        self.setToolTip(text)
        self._refresh()

    def fullText(self) -> str:
        return self._full

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._refresh()

    def _refresh(self) -> None:
        super().setText(self.fontMetrics().elidedText(self._full, Qt.TextElideMode.ElideRight, max(self.width(), 0)))


def _card() -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("card")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(16, 14, 16, 16)
    layout.setSpacing(10)
    return frame, layout


def _labelled(label: QLabel, field: QWidget) -> QVBoxLayout:
    box = QVBoxLayout()
    box.setSpacing(5)
    box.addWidget(label)
    box.addWidget(field)
    return box


class MainWindow(QMainWindow):
    def __init__(self, settings: Settings, active_theme: str):
        super().__init__()
        self.settings = settings
        self._theme = active_theme
        self._info: VideoInfo | None = None
        self._info_url = ""                 # URL the current info / pending request belongs to
        self._info_message: tuple[str, str] = ("info.empty", "")       # (key, tone)
        self._info_detail = ""              # raw yt-dlp text, shown only for unrecognised errors
        self._status: tuple[str, dict, str] = ("status.ready", {}, "")
        self._progress: ProgressState | None = None
        self._last_file = ""
        self._core_version: str | None = None                          # None = not read yet
        # Latest yt-dlp release as far as a lookup has shown. "" means nobody has found out
        # yet, which is not the same as "up to date" and must never be reported as such.
        self._core_latest = ""
        self._core_checked_at = 0.0         # time.monotonic() of the last successful lookup; 0 = never
        self._core_check: CoreUpdateCheckWorker | None = None
        self._info_failed = False           # the last lookup ran and failed, so offer a retry
        self._info_error_code = ""
        self._status_error_code = ""
        self._lookup_after_update = False   # a lookup was held back because the core was being replaced
        self._footer_note: tuple[str, dict] | None = None
        self._app_update: tuple[str, str] | None = None
        self._download: DownloadWorker | None = None
        self._info_worker: InfoWorker | None = None
        self._core_update: CoreUpdateWorker | None = None
        self._threads: set = set()
        self._loading = True                # suppress settings writes while building

        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(make_app_icon())
        self._build()
        self._load_settings_into_widgets()
        self._loading = False
        self.retranslate()
        self._refresh_enabled()

        self._fetch_timer = QTimer(self)
        self._fetch_timer.setSingleShot(True)
        self._fetch_timer.setInterval(500)
        self._fetch_timer.timeout.connect(self._auto_fetch)
        self._footer_timer = QTimer(self)
        self._footer_timer.setSingleShot(True)
        self._footer_timer.setInterval(8000)
        self._footer_timer.timeout.connect(self._clear_footer_note)
        self._fit_timer = QTimer(self)
        self._fit_timer.setSingleShot(True)
        self._fit_timer.setInterval(0)
        self._fit_timer.timeout.connect(self._fit_height)

        self.setMinimumWidth(600)
        self.resize(640, self.sizeHint().height())

    # ------------------------------------------------------------------ build

    def _build(self) -> None:
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        # All content lives in one centred container that stops widening at CONTENT_MAX_WIDTH.
        # Inside it the layout is responsive (see _apply_layout): one column in a small
        # window, two in a wide one.
        frame = QHBoxLayout(root)
        frame.setContentsMargins(0, 0, 0, 0)
        frame.setSpacing(0)
        self.column = QWidget()
        self.column.setMaximumWidth(CONTENT_MAX_WIDTH)
        self._wide: bool | None = None
        # The column takes the width first; only what it cannot use (beyond its cap) is
        # split between the two sides, which centres it.
        frame.addStretch(1)
        frame.addWidget(self.column, 10000)
        frame.addStretch(1)
        outer = QVBoxLayout(self.column)
        outer.setContentsMargins(22, 18, 22, 14)
        outer.setSpacing(14)

        # Header
        header = QHBoxLayout()
        header.setSpacing(12)
        self.title_label = QLabel(APP_NAME)
        self.title_label.setObjectName("appTitle")
        self.language_combo = QComboBox()
        self.language_combo.setObjectName("compact")
        for code in LANGUAGES:
            self.language_combo.addItem(TABLES[code]["lang.name"], code)
        self.language_combo.currentIndexChanged.connect(self._on_language_changed)
        self.theme_toggle = ThemeToggle()
        self.theme_toggle.setDark(self._theme == "dark", animate=False)
        self.theme_toggle.toggled.connect(self._on_theme_toggled)
        header.addWidget(self.title_label)
        header.addStretch(1)
        header.addWidget(self.language_combo)
        header.addWidget(self.theme_toggle)
        outer.addLayout(header)

        # App-update banner (hidden until a newer release is found)
        self.banner = QFrame()
        self.banner.setObjectName("banner")
        banner_row = QHBoxLayout(self.banner)
        banner_row.setContentsMargins(12, 6, 8, 6)
        self.banner_label = QLabel()
        self.banner_open = QPushButton()
        self.banner_open.setObjectName("link")
        self.banner_open.setCursor(Qt.CursorShape.PointingHandCursor)
        self.banner_open.clicked.connect(self._open_app_update)
        self.banner_mute = QPushButton()
        self.banner_mute.setObjectName("link")
        self.banner_mute.setCursor(Qt.CursorShape.PointingHandCursor)
        self.banner_mute.clicked.connect(self._mute_app_update)
        banner_row.addWidget(self.banner_label)
        banner_row.addStretch(1)
        banner_row.addWidget(self.banner_open)
        banner_row.addWidget(self.banner_mute)
        self.banner.hide()
        outer.addWidget(self.banner)

        # The body holds the source card and the side panel; its direction is switched
        # between top-to-bottom and left-to-right by _apply_layout.
        self.body = QBoxLayout(QBoxLayout.Direction.TopToBottom)
        self.body.setSpacing(14)
        outer.addLayout(self.body)
        self._body_index = outer.count() - 1
        self.side = QWidget()
        side = QVBoxLayout(self.side)
        side.setContentsMargins(0, 0, 0, 0)
        side.setSpacing(14)

        # Source card
        card, box = _card()
        self.source_card = card
        self.url_section = QLabel()
        self.url_section.setObjectName("sectionLabel")
        box.addWidget(self.url_section)
        url_row = QHBoxLayout()
        url_row.setSpacing(8)
        self.url_edit = QLineEdit()
        self.url_edit.setClearButtonEnabled(True)
        self.url_edit.textChanged.connect(self._on_url_changed)
        self.url_edit.returnPressed.connect(self._submit_url)
        self.paste_button = QPushButton()
        self.paste_button.clicked.connect(self._paste)
        url_row.addWidget(self.url_edit, 1)
        url_row.addWidget(self.paste_button)
        box.addLayout(url_row)

        # Picture beside the text (one column) or above it (two columns).
        info_row = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        info_row.setSpacing(14)
        self._info_row = info_row
        self.thumb = ThumbnailView()
        info_text = QVBoxLayout()
        info_text.setSpacing(4)
        self.video_title = ElidedLabel()
        self.video_title.setObjectName("videoTitle")
        self.video_meta = ElidedLabel()
        self.video_meta.setObjectName("videoMeta")
        self.info_message = QLabel()
        self.info_message.setObjectName("infoMessage")
        self.info_message.setWordWrap(True)
        # Looking a video up is automatic, so there is no "load" button. This link
        # appears only after a lookup has failed, as the way to try again.
        self.retry_button = QPushButton()
        self.retry_button.setObjectName("link")
        self.retry_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.retry_button.clicked.connect(self._retry_info)
        self.retry_button.hide()
        # Shown beside a failed lookup only when a newer yt-dlp is known to exist.
        self.info_update_button = QPushButton()
        self.info_update_button.setObjectName("link")
        self.info_update_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.info_update_button.clicked.connect(self._update_core_clicked)
        self.info_update_button.hide()
        info_links = QHBoxLayout()
        info_links.setSpacing(14)
        info_links.addWidget(self.info_update_button)
        info_links.addWidget(self.retry_button)
        info_links.addStretch(1)
        info_text.addStretch(1)
        info_text.addWidget(self.video_title)
        info_text.addWidget(self.video_meta)
        info_text.addWidget(self.info_message)
        info_text.addLayout(info_links)
        info_text.addStretch(1)
        info_row.addWidget(self.thumb)
        info_row.addLayout(info_text, 1)
        box.addLayout(info_row)
        box.addStretch(1)                   # in two columns the card is tall; keep its content at the top
        self.body.addWidget(card)
        self.body.addWidget(self.side)

        # Format card
        card, box = _card()
        self.format_section = QLabel()
        self.format_section.setObjectName("sectionLabel")
        box.addWidget(self.format_section)
        seg_row = QHBoxLayout()
        seg_row.setSpacing(0)
        self.video_button = QPushButton()
        self.video_button.setObjectName("segLeft")
        self.audio_button = QPushButton()
        self.audio_button.setObjectName("segRight")
        self.kind_group = QButtonGroup(self)
        for button in (self.video_button, self.audio_button):
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            self.kind_group.addButton(button)
            seg_row.addWidget(button)
        seg_row.addStretch(1)
        self.kind_group.buttonClicked.connect(self._on_kind_changed)
        box.addLayout(seg_row)

        self.option_pages = QStackedWidget()
        video_page = QWidget()
        video_row = QHBoxLayout(video_page)
        video_row.setContentsMargins(0, 0, 0, 0)
        video_row.setSpacing(12)
        self.mode_label = QLabel()
        self.mode_label.setObjectName("fieldLabel")
        self.mode_combo = QComboBox()
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        self.quality_label = QLabel()
        self.quality_label.setObjectName("fieldLabel")
        self.quality_combo = QComboBox()
        self.quality_combo.currentIndexChanged.connect(self._on_quality_changed)
        video_row.addLayout(_labelled(self.mode_label, self.mode_combo), 3)
        video_row.addLayout(_labelled(self.quality_label, self.quality_combo), 2)

        audio_page = QWidget()
        audio_row = QHBoxLayout(audio_page)
        audio_row.setContentsMargins(0, 0, 0, 0)
        audio_row.setSpacing(12)
        self.audio_format_label = QLabel()
        self.audio_format_label.setObjectName("fieldLabel")
        self.audio_format_combo = QComboBox()
        self.audio_format_combo.currentIndexChanged.connect(self._on_audio_format_changed)
        self.bitrate_label = QLabel()
        self.bitrate_label.setObjectName("fieldLabel")
        self.bitrate_combo = QComboBox()
        for rate in MP3_BITRATES:
            self.bitrate_combo.addItem(f"{rate} kbps", rate)
        self.bitrate_combo.currentIndexChanged.connect(self._on_bitrate_changed)
        audio_row.addLayout(_labelled(self.audio_format_label, self.audio_format_combo), 3)
        audio_row.addLayout(_labelled(self.bitrate_label, self.bitrate_combo), 2)

        self.option_pages.addWidget(video_page)
        self.option_pages.addWidget(audio_page)
        box.addWidget(self.option_pages)

        self.hint = QLabel()
        self.hint.setObjectName("hint")
        self.hint.setWordWrap(True)
        self.hint.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        box.addWidget(self.hint)
        side.addWidget(card)

        # Destination card
        card, box = _card()
        self.output_section = QLabel()
        self.output_section.setObjectName("sectionLabel")
        box.addWidget(self.output_section)
        out_row = QHBoxLayout()
        out_row.setSpacing(8)
        self.output_edit = QLineEdit()
        self.output_edit.setReadOnly(True)
        self.browse_button = QPushButton()
        self.browse_button.clicked.connect(self._browse)
        self.open_button = QPushButton()
        self.open_button.clicked.connect(self._open_output_dir)
        out_row.addWidget(self.output_edit, 1)
        out_row.addWidget(self.browse_button)
        out_row.addWidget(self.open_button)
        box.addLayout(out_row)
        side.addWidget(card)
        side.addStretch(1)                  # in two columns the download controls sit at the bottom

        # Action area
        self.progress_bar = QProgressBar()
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setRange(0, PROGRESS_STEPS)
        side.addWidget(self.progress_bar)
        action_row = QHBoxLayout()
        action_row.setSpacing(10)
        self.status_label = QLabel()
        self.status_label.setObjectName("status")
        self.status_label.setWordWrap(True)     # error messages must stay readable in full
        self.status_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.show_button = QPushButton()
        self.show_button.setObjectName("link")
        self.show_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.show_button.clicked.connect(self._show_last_file)
        self.show_button.hide()
        self.download_button = QPushButton()
        self.download_button.setObjectName("primary")
        self.download_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.download_button.setMinimumWidth(120)
        self.download_button.clicked.connect(self._download_clicked)
        self.status_update_button = QPushButton()
        self.status_update_button.setObjectName("link")
        self.status_update_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.status_update_button.clicked.connect(self._update_core_clicked)
        self.status_update_button.hide()
        action_row.addWidget(self.status_label, 1)
        action_row.addWidget(self.status_update_button)
        action_row.addWidget(self.show_button)
        action_row.addWidget(self.download_button)
        side.addLayout(action_row)

        # Footer
        footer = QHBoxLayout()
        footer.setSpacing(6)
        self.core_label = ElidedLabel()
        self.core_label.setObjectName("footer")
        self.core_label.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        self.core_button = QPushButton()
        self.core_button.setObjectName("link")
        self.core_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.core_button.clicked.connect(self._update_core_clicked)
        self.version_label = QLabel(f"v{__version__}")
        self.version_label.setObjectName("footer")
        footer.addWidget(self.core_label, 1)
        footer.addWidget(self.core_button)
        footer.addSpacing(8)
        footer.addWidget(self.version_label)
        outer.addLayout(footer)
        outer.addStretch(1)                 # one column: spare height goes below the content
        self._outer = outer
        self._spacer_index = outer.count() - 1
        self._apply_layout(wide=False)

        # Clicking a button with the mouse must not leave a focus frame sitting on it.
        # Keyboard users still get the frame: Tab moves focus as before.
        for button in self.findChildren(QPushButton):
            button.setFocusPolicy(Qt.FocusPolicy.TabFocus)

        # The stylesheet's row padding only applies to drop-down lists drawn by the styled
        # delegate; the combo box's own default delegate ignores it and packs rows tightly.
        for combo in self.findChildren(QComboBox):
            combo.setItemDelegate(QStyledItemDelegate(combo))

    # --------------------------------------------------------------- settings

    def _load_settings_into_widgets(self) -> None:
        s = self.settings
        if not s.output_dir:
            s.output_dir = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
        self.output_edit.setText(s.output_dir)
        self.language_combo.setCurrentIndex(max(0, self.language_combo.findData(language())))
        (self.audio_button if s.kind == "audio" else self.video_button).setChecked(True)
        self.option_pages.setCurrentIndex(1 if s.kind == "audio" else 0)
        self.bitrate_combo.setCurrentIndex(max(0, self.bitrate_combo.findData(s.mp3_bitrate)))

    def _save(self) -> None:
        if self._loading:
            return
        try:
            settings_store.save(self.settings)
        except OSError:
            pass    # settings are a convenience; failing to store them must not break a download

    # ------------------------------------------------------------ translation

    def retranslate(self) -> None:
        """(Re)apply every visible string in the current language."""
        self._loading = True
        self.theme_toggle.setToolTip(tr("theme.to_light") if self._theme == "dark" else tr("theme.to_dark"))
        self.theme_toggle.setAccessibleName(self.theme_toggle.toolTip())
        self.language_combo.setToolTip(tr("lang.tooltip"))
        self.url_section.setText(tr("url.label"))
        self.url_edit.setPlaceholderText(tr("url.placeholder"))
        self.paste_button.setText(tr("url.paste"))
        self.retry_button.setText(tr("info.retry"))
        self.info_update_button.setText(tr("advice.button"))
        self.status_update_button.setText(tr("advice.button"))
        self.format_section.setText(tr("opt.format"))
        self.video_button.setText(tr("opt.video"))
        self.audio_button.setText(tr("opt.audio"))
        self.mode_label.setText(tr("opt.mode"))
        self.quality_label.setText(tr("opt.quality"))
        self.audio_format_label.setText(tr("opt.audio_format"))
        self.bitrate_label.setText(tr("opt.bitrate"))
        self.output_section.setText(tr("out.label"))
        self.output_edit.setPlaceholderText(tr("out.placeholder"))
        self.browse_button.setText(tr("out.browse"))
        self.open_button.setText(tr("out.open"))
        self.show_button.setText(tr("status.show"))
        self.core_button.setText(tr("core.update"))
        self.core_button.setToolTip(tr("core.update.tooltip"))
        self.banner_open.setText(tr("app.update.open"))
        self.banner_mute.setText(tr("app.update.mute"))

        self.mode_combo.clear()
        self.mode_combo.addItem(tr("opt.mode.compat"), "compat")
        self.mode_combo.addItem(tr("opt.mode.best"), "best")
        self.mode_combo.setCurrentIndex(max(0, self.mode_combo.findData(self.settings.video_mode)))
        self.audio_format_combo.clear()
        for code in AUDIO_FORMATS:
            self.audio_format_combo.addItem(tr(f"audio.{code}"), code)
        self.audio_format_combo.setCurrentIndex(max(0, self.audio_format_combo.findData(self.settings.audio_format)))
        self._loading = False

        self._rebuild_quality()
        self._render_info()
        self._render_status()
        self._render_footer()
        self._render_banner()
        self._update_hint()
        self._refresh_enabled()

    # ------------------------------------------------------------------ theme

    def _on_theme_toggled(self, dark: bool) -> None:
        self._theme = "dark" if dark else "light"
        self.settings.theme = self._theme
        theme.apply(QApplication.instance(), self._theme)
        self.theme_toggle.setToolTip(tr("theme.to_light") if dark else tr("theme.to_dark"))
        self.theme_toggle.setAccessibleName(self.theme_toggle.toolTip())
        self._save()

    def _on_language_changed(self) -> None:
        if self._loading:
            return
        code = self.language_combo.currentData()
        set_language(code)
        self.settings.language = code
        self._save()
        self.retranslate()

    # -------------------------------------------------------------- URL / info

    def _paste(self) -> None:
        text = QApplication.clipboard().text().strip()
        if text:
            self.url_edit.setText(text)
            self._submit_url()

    def _on_url_changed(self) -> None:
        self._fetch_timer.start()
        text = self.url_edit.text()
        url = normalise_url(text)
        if url is None or url != self._info_url:
            # A playlist link is worth flagging at once; anything else just resets the card.
            if classify_url(text) == "playlist":
                self._clear_info("err.playlist", "error")
            else:
                self._clear_info("info.empty")
        self._refresh_enabled()

    def _auto_fetch(self) -> None:
        """A moment after typing stops: look the URL up if that has not been done yet."""
        url = normalise_url(self.url_edit.text())
        if url and url != self._info_url and self._download is None:
            self._lookup(url)

    def _submit_url(self) -> None:
        """Enter or Paste: look the URL up now, and say why if it is not usable."""
        self._fetch_timer.stop()
        text = self.url_edit.text()
        url = normalise_url(text)
        if url is None:
            self._clear_info("err.playlist" if classify_url(text) == "playlist" else "err.bad_url", "error")
            return
        if self._download is not None:
            return
        loaded_or_loading = url == self._info_url and (self._info is not None or self._info_worker is not None)
        if not loaded_or_loading:
            self._lookup(url)

    def _retry_info(self) -> None:
        url = normalise_url(self.url_edit.text())
        if url is not None and self._download is None and self._info_worker is None:
            self._lookup(url)

    def _lookup(self, url: str) -> None:
        """Start a lookup, or hold it until the core has finished being replaced.

        yt-dlp.exe is briefly missing while it is swapped, and a lookup started in
        that window would wrongly report missing components.
        """
        if self._core_update is not None:
            self._clear_info("info.loading")
            self._lookup_after_update = True
            return
        self._start_info(url)

    def _clear_info(self, key: str, tone: str = "") -> None:
        if self._info_worker is not None:
            self._info_worker.cancel()
            self._info_worker = None
        self._info = None
        self._info_url = ""
        self._info_failed = False
        self._info_error_code = ""
        self._info_message = (key, tone)
        self._info_detail = ""
        self.thumb.clear()
        self._render_info()
        self._rebuild_quality()
        self._update_hint()

    def _start_info(self, url: str) -> None:
        self._clear_info("info.loading")
        self._info_url = url
        worker = InfoWorker(url, self)
        worker.succeeded.connect(self._on_info_ok)
        worker.failed.connect(self._on_info_failed)
        self._info_worker = worker
        self._track(worker)
        worker.start()

    def _on_info_ok(self, url: str, info: VideoInfo) -> None:
        if url != self._info_url:
            return                      # a newer request superseded this one
        self._info_worker = None
        self._info = info
        self._info_message = ("", "")
        self._render_info()
        self._rebuild_quality()
        self._update_hint()
        if info.thumbnail_urls:
            worker = ThumbnailWorker(info.video_id, info.thumbnail_urls, self)
            worker.loaded.connect(self._on_thumbnail)
            self._track(worker)
            worker.start()

    def _on_info_failed(self, url: str, code: str, text: str) -> None:
        if url != self._info_url or code == "cancelled":
            return
        self._info_worker = None
        self._info = None
        self._info_failed = True
        self._info_error_code = code
        self._info_message = (f"err.{code}", "error")
        self._info_detail = text
        self._render_info()
        self._refresh_enabled()
        self._find_out_latest_core_if_useful(code)

    def _on_thumbnail(self, video_id: str, data: bytes) -> None:
        if self._info is None or self._info.video_id != video_id:
            return                      # the picture of a video that is no longer the one shown
        pixmap = QPixmap()
        if pixmap.loadFromData(data):
            self.thumb.setPixmap(pixmap)

    def _render_info(self) -> None:
        has_info = self._info is not None
        self.video_title.setVisible(has_info)
        self.video_meta.setVisible(has_info)
        self.info_message.setVisible(not has_info)
        self.retry_button.setVisible(self._info_failed and not has_info)
        if has_info:
            self.info_update_button.hide()
            info = self._info
            self.video_title.setFullText(info.title)
            self.video_meta.setFullText(" · ".join(p for p in (info.uploader, format_duration(info.duration)) if p))
            return
        key, tone = self._info_message
        advice, offer_update = self._core_advice(self._info_error_code)
        text = tr(key, detail=self._info_detail) if key else ""
        self.info_message.setText(f"{text}\n{advice}" if advice else text)
        self.info_update_button.setVisible(offer_update)
        self._request_fit()
        color = theme.colors(self._theme)["danger"] if tone == "error" else ""
        self.info_message.setStyleSheet(f"color: {color};" if color else "")

    # ---------------------------------------------------------------- options

    def _on_kind_changed(self) -> None:
        self.settings.kind = "audio" if self.audio_button.isChecked() else "video"
        self.option_pages.setCurrentIndex(1 if self.settings.kind == "audio" else 0)
        self._update_hint()
        self._refresh_enabled()
        self._save()

    def _on_mode_changed(self) -> None:
        if self._loading:
            return
        self.settings.video_mode = self.mode_combo.currentData() or "compat"
        self._rebuild_quality()
        self._update_hint()
        self._save()

    def _on_quality_changed(self) -> None:
        if self._loading:
            return
        self.settings.video_height = int(self.quality_combo.currentData() or 0)
        self._save()

    def _on_audio_format_changed(self) -> None:
        if self._loading:
            return
        self.settings.audio_format = self.audio_format_combo.currentData() or "mp3"
        self._update_hint()
        self._refresh_enabled()
        self._save()

    def _on_bitrate_changed(self) -> None:
        if self._loading:
            return
        self.settings.mp3_bitrate = int(self.bitrate_combo.currentData() or 192)
        self._save()

    def _rebuild_quality(self) -> None:
        """Fill the quality list from the loaded video's real formats, keeping the user's choice if it still exists."""
        mode = self.settings.video_mode
        heights = self._info.heights(mode) if self._info is not None else DEFAULT_HEIGHTS[mode]
        was_loading, self._loading = self._loading, True
        self.quality_combo.clear()
        self.quality_combo.addItem(tr("opt.quality.best"), 0)
        for height in heights:
            self.quality_combo.addItem(f"{height}p", height)
        index = self.quality_combo.findData(self.settings.video_height)
        self.quality_combo.setCurrentIndex(index if index >= 0 else 0)
        self._loading = was_loading

    def _selected_height(self) -> int:
        """The height actually offered right now; a saved height the video lacks falls back to best."""
        return int(self.quality_combo.currentData() or 0)

    def _update_hint(self) -> None:
        s = self.settings
        text = ""
        if s.kind == "audio":
            text = tr("hint.mp3") if s.audio_format == "mp3" else tr("hint.original")
        elif s.video_mode == "best":
            text = tr("hint.best")
        else:
            text = tr("hint.compat")
            if self._info is not None and self._info.heights_best:
                compat, best = self._info.heights_compat, self._info.heights_best
                if compat and best[0] > compat[0]:
                    text = tr("hint.compat_cap", h=compat[0])
        self.hint.setText(text)

    # ------------------------------------------------------------ destination

    def _browse(self) -> None:
        start = self.settings.output_dir if os.path.isdir(self.settings.output_dir) else ""
        chosen = QFileDialog.getExistingDirectory(self, tr("out.dialog"), start)
        if chosen:
            self.settings.output_dir = os.path.normpath(chosen)
            self.output_edit.setText(self.settings.output_dir)
            self._refresh_enabled()
            self._save()

    def _open_output_dir(self) -> None:
        if os.path.isdir(self.settings.output_dir):
            QDesktopServices.openUrl(QUrl.fromLocalFile(self.settings.output_dir))

    def _show_last_file(self) -> None:
        if self._last_file and os.path.isfile(self._last_file):
            try:
                subprocess.Popen([paths.system_exe("explorer.exe"), "/select,", os.path.normpath(self._last_file)])
            except OSError:
                self._open_output_dir()
        else:
            self._open_output_dir()

    # --------------------------------------------------------------- download

    def _download_clicked(self) -> None:
        if self._download is not None:
            self._set_status("status.cancelling")
            self.download_button.setEnabled(False)
            self._download.cancel()
            return
        url = normalise_url(self.url_edit.text())
        if url is None:
            self._set_status("err.bad_url", tone="error")
            return
        if not self.settings.output_dir:
            self._set_status("err.no_output_dir", tone="error")
            return

        s = self.settings
        request = DownloadRequest(
            url=url, output_dir=s.output_dir, kind=s.kind, video_mode=s.video_mode,
            video_height=self._selected_height(), audio_format=s.audio_format, mp3_bitrate=s.mp3_bitrate,
        )
        self._last_file = ""
        self.show_button.hide()
        self.status_label.setToolTip("")
        self._progress = None
        self.progress_bar.setRange(0, 0)        # indeterminate until the first real progress
        self._set_status("status.preparing")

        worker = DownloadWorker(request, self)
        worker.progressed.connect(self._on_progress)
        worker.completed.connect(self._on_download_done)
        self._download = worker
        self._track(worker)
        self._refresh_enabled()
        worker.start()

    def _on_progress(self, state: ProgressState) -> None:
        if self._download is None or self._status[0] == "status.cancelling":
            return
        self._progress = state
        if state.phase == "preparing":
            self.progress_bar.setRange(0, 0)
        else:
            self.progress_bar.setRange(0, PROGRESS_STEPS)
            self.progress_bar.setValue(round(state.fraction * PROGRESS_STEPS))
        self._status = ("progress", {}, "")
        self._render_status()

    def _on_download_done(self, result: DownloadResult) -> None:
        self._download = None
        self._progress = None
        self.progress_bar.setRange(0, PROGRESS_STEPS)
        if result.status in ("ok", "exists"):
            self._last_file = result.filepath
            self.progress_bar.setValue(PROGRESS_STEPS)
            key = "status.done" if result.status == "ok" else "status.exists"
            self._set_status(key, tone="success" if result.status == "ok" else "",
                             name=shorten_middle(Path(result.filepath).name))
            self.status_label.setToolTip(result.filepath)
            self.show_button.show()
            self._refresh_enabled()
            return
        self._last_file = ""
        self.show_button.hide()
        self.status_label.setToolTip("")
        self.progress_bar.setValue(0)
        if result.status == "cancelled":
            self._set_status("status.cancelled")
        else:
            self._set_status(f"err.{result.error_code}", tone="error", error_code=result.error_code,
                             detail=result.error_text)
            self._find_out_latest_core_if_useful(result.error_code)
        self._refresh_enabled()

    def _set_status(self, key: str, tone: str = "", error_code: str = "", **values) -> None:
        self._status = (key, values, tone)
        self._status_error_code = error_code
        self._render_status()

    def _render_status(self) -> None:
        key, values, tone = self._status
        if key == "progress" and self._progress is not None:
            text = self._progress_text(self._progress)
        else:
            text = tr(key, **values) if values else tr(key)
        advice, offer_update = self._core_advice(self._status_error_code)
        if advice:
            text = f"{text} {advice}"
        self.status_update_button.setVisible(offer_update)
        self.status_label.setText(text)
        self._request_fit()
        if self.status_label.property("tone") != tone:
            self.status_label.setProperty("tone", tone)
            self.status_label.style().unpolish(self.status_label)
            self.status_label.style().polish(self.status_label)

    @staticmethod
    def _progress_text(state: ProgressState) -> str:
        if state.phase != "downloading":
            return tr(f"status.{state.phase}")
        if state.parts > 1:
            head = tr("status.downloading_part", i=state.part, n=state.parts)
        else:
            head = tr("status.downloading")
        pieces = [f"{head}  {state.fraction * 100:.0f}%"]
        speed = format_speed(state.speed)
        if speed:
            pieces.append(speed)
        if state.eta is not None and state.eta > 0:
            pieces.append(tr("status.eta", eta=format_duration(state.eta)))
        return " · ".join(pieces)

    # ------------------------------------------------------------ core update

    def start_background_checks(self) -> None:
        """Kick off the startup lookups. Separate from __init__ so tests can build a window offline."""
        worker = CoreVersionWorker(self)
        worker.resolved.connect(self._on_core_version)
        self._track(worker)
        worker.start()
        if self.settings.check_core_update:
            self._start_core_check(self._on_startup_core_check)
        if self.settings.check_app_update and APP_REPO:
            checker = AppUpdateWorker(__version__, APP_REPO, self)
            checker.found.connect(self._on_app_update)
            self._track(checker)
            checker.start()

    def _on_core_version(self, version: str) -> None:
        self._core_version = version
        self._render_core_state()

    def _start_core_check(self, on_result) -> None:
        if self._core_check is not None:
            return                          # one lookup at a time is plenty
        worker = CoreUpdateCheckWorker(self)
        worker.checked.connect(on_result)
        worker.finished.connect(self._core_check_finished)
        self._core_check = worker
        self._track(worker)
        worker.start()

    def _core_check_finished(self) -> None:
        self._core_check = None

    def _record_core_check(self, current: str, latest: str) -> bool:
        """Store what a lookup found. Returns True when a newer core really is available."""
        if not self._core_version:
            self._core_version = current
        self._core_latest = latest
        self._core_checked_at = time.monotonic()
        self._render_core_state()
        return is_newer(latest, self._core_version)

    def _newer_core_known(self) -> bool:
        return bool(self._core_version and self._core_latest and is_newer(self._core_latest, self._core_version))

    def _core_answer_is_fresh(self) -> bool:
        """Whether "this is the latest" can still be believed.

        The app may stay open for days while a fixed yt-dlp is released, so an
        "up to date" answer is only trusted for a while. A newer version, once
        seen, stays true and needs no refreshing.
        """
        return self._core_checked_at > 0 and time.monotonic() - self._core_checked_at < CORE_ANSWER_LIFETIME

    def _on_startup_core_check(self, current: str, latest: str) -> None:
        """Start-up lookup: when a newer yt-dlp exists, ask, unless the app is busy."""
        if not self._record_core_check(current, latest):
            return                          # up to date, or updated by hand while the lookup ran
        if self._download is not None or self._core_update is not None:
            return                          # never interrupt; the footer note and the button remain
        if self._ask_core_update(self._core_version, latest):
            self._update_core_clicked()

    def _on_quiet_core_check(self, current: str, latest: str) -> None:
        """Lookup made because something failed: the answer shows up beside the error, never as a dialog."""
        self._record_core_check(current, latest)

    def _find_out_latest_core_if_useful(self, error_code: str) -> None:
        """After a failure a newer core might fix, find out whether one exists.

        Skipped when a newer core is already known, and when the last answer is
        recent enough, which also keeps repeated failures from hammering GitHub.
        """
        if error_code not in CORE_MAY_FIX or self._core_update is not None:
            return
        if self._newer_core_known() or self._core_answer_is_fresh():
            return
        self._start_core_check(self._on_quiet_core_check)

    def _core_advice(self, error_code: str) -> tuple[str, bool]:
        """What to add to an error message about the core, and whether to offer the update button.

        Worked out when the message is drawn, so it follows a language switch and
        disappears once the core has been updated. It says "not the latest" only
        when a lookup has actually shown a newer release; when nobody has found
        out yet it says nothing about versions at all.
        """
        if error_code not in CORE_MAY_FIX or not self._core_version or not self._core_latest:
            return "", False
        if self._newer_core_known():
            return tr("advice.update", current=self._core_version, latest=self._core_latest), True
        if error_code in CORE_SIDE and self._core_answer_is_fresh():
            return tr("advice.latest"), False       # never from a stale answer: a fix may have shipped since
        return "", False

    def _render_core_state(self) -> None:
        """Redraw everything that depends on the installed or latest core version."""
        self._render_footer()
        self._render_info()
        self._render_status()
        self._refresh_enabled()

    def _core_update_box(self, current: str, latest: str) -> tuple[QMessageBox, QPushButton]:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle(tr("coreupd.title"))
        box.setText(tr("coreupd.text", latest=latest, current=current))
        box.setInformativeText(tr("coreupd.info"))
        update = box.addButton(tr("coreupd.yes"), QMessageBox.ButtonRole.AcceptRole)
        later = box.addButton(tr("coreupd.later"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(update)
        box.setEscapeButton(later)          # Esc or closing the box means "later"
        return box, update

    def _ask_core_update(self, current: str, latest: str) -> bool:
        box, update = self._core_update_box(current, latest)
        box.exec()
        return box.clickedButton() is update

    def _update_core_clicked(self) -> None:
        if self._core_update is not None or self._download is not None:
            return
        if self._info_worker is not None:
            # A lookup in flight would be using the very file about to be replaced.
            self._clear_info("info.loading")
            self._lookup_after_update = True
        self._footer_timer.stop()
        self._footer_note = ("core.checking", {})
        worker = CoreUpdateWorker(self)
        worker.progressed.connect(self._on_core_progress)
        worker.succeeded.connect(self._on_core_updated)
        worker.failed.connect(self._on_core_failed)
        self._core_update = worker
        self._track(worker)
        self._render_footer()
        self._refresh_enabled()
        worker.start()

    def _on_core_progress(self, fraction: float) -> None:
        if fraction >= 1.0:
            # Downloaded; checking it and trying it out can take a while (antivirus scans a new exe).
            self._footer_note = ("core.verifying", {})
        else:
            self._footer_note = ("core.downloading", {"pct": int(fraction * 100)})
        self._render_footer()

    def _on_core_updated(self, result) -> None:
        self._core_update = None
        self._core_version = result.new_version
        self._core_latest = result.new_version      # the updater just compared against the newest release
        self._core_checked_at = time.monotonic()
        if result.status == "current":
            self._footer_note = ("core.current", {"v": result.new_version})
        elif result.old_version:
            self._footer_note = ("core.updated", {"old": result.old_version, "new": result.new_version})
        else:
            self._footer_note = ("core.installed", {"new": result.new_version})
        replaced = result.status == "updated"
        if replaced and self._status_error_code in CORE_MAY_FIX:
            # That failure belonged to the old core; do not leave it on screen as if it still applied.
            self._set_status("status.ready")
        self._finish_core_update(retry_failed_lookup=replaced)

    def _on_core_failed(self, code: str) -> None:
        self._core_update = None
        self._footer_note = (f"upd.err.{code}", {})
        self._finish_core_update(retry_failed_lookup=False)

    def _finish_core_update(self, retry_failed_lookup: bool) -> None:
        self._render_core_state()
        self._footer_timer.start()
        # Look the video up again if a lookup was held back, or if it had failed with the
        # old core. A failed download is not restarted: that is the user's call.
        retry = retry_failed_lookup and self._info_failed and self._info_error_code in CORE_MAY_FIX
        if self._lookup_after_update or retry:
            self._lookup_after_update = False
            url = normalise_url(self.url_edit.text())
            if url is not None and self._download is None and self._info is None:
                self._start_info(url)

    def _clear_footer_note(self) -> None:
        self._footer_note = None
        self._render_footer()

    def _render_footer(self) -> None:
        if self._footer_note is not None:
            key, values = self._footer_note
            text = tr(key, **values) if values else tr(key)
        elif self._core_version and self._core_latest and is_newer(self._core_latest, self._core_version):
            text = tr("core.version_new", v=self._core_version, latest=self._core_latest)
        elif self._core_version:
            text = tr("core.version", v=self._core_version)
        elif self._core_version is None:
            text = ""
        else:
            text = tr("core.unknown")
        self.core_label.setFullText(text)

    # ------------------------------------------------------------- app update

    def _on_app_update(self, tag: str, url: str) -> None:
        self._app_update = (tag, url)
        self._render_banner()

    def _render_banner(self) -> None:
        if self._app_update is None:
            self.banner.hide()
            return
        self.banner_label.setText(tr("app.update", tag=self._app_update[0]))
        self.banner.show()

    def _open_app_update(self) -> None:
        if self._app_update is not None:
            QDesktopServices.openUrl(QUrl(self._app_update[1]))

    def _mute_app_update(self) -> None:
        self.settings.check_app_update = False
        self._app_update = None
        self._render_banner()
        self._save()

    # ---------------------------------------------------------------- general

    def _refresh_enabled(self) -> None:
        downloading = self._download is not None
        updating = self._core_update is not None
        idle = not downloading
        for widget in (self.url_edit, self.paste_button, self.retry_button, self.video_button, self.audio_button,
                       self.mode_combo, self.quality_combo, self.audio_format_combo, self.browse_button):
            widget.setEnabled(idle)
        self.bitrate_combo.setEnabled(idle and self.settings.audio_format == "mp3")
        for button in (self.core_button, self.info_update_button, self.status_update_button):
            button.setEnabled(idle and not updating)
        self.download_button.setText(tr("act.cancel") if downloading else tr("act.download"))
        if downloading:
            self.download_button.setEnabled(self._status[0] != "status.cancelling")
        else:
            ready = normalise_url(self.url_edit.text()) is not None and bool(self.settings.output_dir)
            self.download_button.setEnabled(ready and not updating)

    def _apply_layout(self, wide: bool) -> None:
        """Arrange the content for a wide window (two columns) or a small one (one column).

        Wide:  source card with a large preview on the left, options and the download
               controls on the right; both fill the window's height.
        Small: everything stacked at its natural height, with spare room at the bottom.
        The widgets are the same in both; only directions and stretch factors change.
        """
        if wide == self._wide:
            return
        self._wide = wide
        if wide:
            self.body.setDirection(QBoxLayout.Direction.LeftToRight)
            self.body.setStretch(0, 5)
            self.body.setStretch(1, 4)
            self._info_row.setDirection(QBoxLayout.Direction.TopToBottom)
        else:
            self.body.setDirection(QBoxLayout.Direction.TopToBottom)
            self.body.setStretch(0, 0)
            self.body.setStretch(1, 0)
            self._info_row.setDirection(QBoxLayout.Direction.LeftToRight)
        self.thumb.setFluid(wide)
        self._info_row.setStretch(0, 0)
        self._info_row.setStretch(1, 0 if wide else 1)
        self._outer.setStretch(self._body_index, 1 if wide else 0)
        self._outer.setStretch(self._spacer_index, 0 if wide else 1)

    def _request_fit(self) -> None:
        timer = getattr(self, "_fit_timer", None)       # messages are first drawn before the timer exists
        if timer is not None:
            timer.start()

    def _fit_height(self) -> None:
        """Grow the window when a wrapped message needs more room than it has.

        A top-level window does not enlarge itself for word-wrapped text, so a
        three-line error would otherwise squeeze and clip the controls below it.
        It only ever grows; shrinking under the user's hands would be worse.
        """
        if self._wide:
            return          # two columns already fill the height; the preview gives way instead
        column = self.column
        needed = column.layout().totalHeightForWidth(column.width())
        extra = needed - column.height()
        if extra > 0 and not (self.isMaximized() or self.isFullScreen()):
            self.resize(self.width(), self.height() + extra)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply_layout(self.width() >= WIDE_LAYOUT_FROM)
        self._request_fit()                             # narrowing the window re-wraps the text

    def _track(self, thread) -> None:
        """Keep a reference to a running thread so it is not destroyed mid-run."""
        self._threads.add(thread)
        thread.finished.connect(lambda t=thread: self._threads.discard(t))

    def closeEvent(self, event) -> None:
        if self._download is not None:
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Question)
            box.setWindowTitle(tr("close.title"))
            box.setText(tr("close.text"))
            yes = box.addButton(tr("close.yes"), QMessageBox.ButtonRole.DestructiveRole)
            keep = box.addButton(tr("close.no"), QMessageBox.ButtonRole.RejectRole)
            box.setDefaultButton(keep)
            box.exec()
            if box.clickedButton() is not yes:
                event.ignore()
                return
            self._download.cancel()
        if self._info_worker is not None:
            self._info_worker.cancel()
        self._loading = False
        self._save()
        # Hide first: the window is gone for the user at once, while background
        # threads (a cancelled download, a slow network lookup) are given time to end.
        self.hide()
        updating = self._core_update
        if updating is not None:
            # Stops a download in progress and leaves the old core untouched. If the swap
            # has already begun it finishes instead, so it gets longer than the others:
            # leaving while yt-dlp.exe is half replaced would break the app.
            updating.cancel()
            updating.wait(90000)
        for thread in list(self._threads):
            thread.wait(20000)
        event.accept()
