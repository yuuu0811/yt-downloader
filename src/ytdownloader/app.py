"""Application start-up."""

from __future__ import annotations

import sys

from PySide6.QtCore import QLocale
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from . import APP_ID, APP_NAME, __version__
from .core import settings as settings_store
from .i18n import language_for_locale, set_language
from .ui import theme
from .ui.main_window import MainWindow


def create_app(argv: list[str] | None = None) -> QApplication:
    app = QApplication.instance() or QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName(APP_ID)
    app.setApplicationDisplayName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setStyle("Fusion")
    font = QFont()
    font.setFamilies(["Segoe UI", "Microsoft JhengHei UI", "Microsoft JhengHei"])
    font.setPointSize(10)
    app.setFont(font)
    return app


def create_window(app: QApplication, settings: settings_store.Settings | None = None) -> MainWindow:
    """Build the main window with language and theme resolved from settings or the system."""
    settings = settings if settings is not None else settings_store.load()
    set_language(settings.language or language_for_locale(QLocale.system().name()))
    active_theme = settings.theme or theme.system_theme()
    theme.apply(app, active_theme)
    return MainWindow(settings, active_theme)


def main() -> int:
    if "--self-test" in sys.argv:
        from . import selftest
        return selftest.main(sys.argv)
    app = create_app()
    window = create_window(app)
    window.show()
    window.start_background_checks()
    return app.exec()
