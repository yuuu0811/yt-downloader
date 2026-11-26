"""Light and dark palettes and the stylesheet built from them."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication

from ..core import paths

LIGHT = {
    "bg": "#F4F5F9",
    "surface": "#FFFFFF",
    "border": "#DCE0EA",
    "text": "#1B1F2E",
    "muted": "#687086",
    "accent": "#4C54D6",
    "accent_hover": "#3F47C2",
    "accent_text": "#FFFFFF",
    "field": "#FFFFFF",
    "soft": "#ECEEF5",
    "soft_hover": "#E1E4EE",
    "danger": "#B93232",
    "success": "#1B7F54",
    "disabled_text": "#A4AABA",
    "thumb": "#E7E9F1",
    "chevron": "chevron-light.svg",
}

DARK = {
    "bg": "#13151B",
    "surface": "#1C1F28",
    "border": "#2D3240",
    "text": "#E7E9F2",
    "muted": "#959CB0",
    "accent": "#868EFF",
    "accent_hover": "#9BA1FF",
    "accent_text": "#11121A",
    "field": "#161920",
    "soft": "#262A36",
    "soft_hover": "#2F3442",
    "danger": "#FF8D8D",
    "success": "#63D6A3",
    "disabled_text": "#5B6274",
    "thumb": "#262A36",
    "chevron": "chevron-dark.svg",
}

PALETTES = {"light": LIGHT, "dark": DARK}


def system_theme() -> str:
    scheme = QGuiApplication.styleHints().colorScheme()
    return "dark" if scheme == Qt.ColorScheme.Dark else "light"


def colors(theme: str) -> dict[str, str]:
    return PALETTES.get(theme, LIGHT)


def _stylesheet(c: dict[str, str]) -> str:
    chevron = (paths.assets_dir() / c["chevron"]).as_posix()
    return f"""
    QWidget {{ color: {c['text']}; font-size: 10pt; }}
    QMainWindow, #root {{ background: {c['bg']}; }}
    QToolTip {{ background: {c['surface']}; color: {c['text']}; border: 1px solid {c['border']}; padding: 4px 6px; }}

    #card {{ background: {c['surface']}; border: 1px solid {c['border']}; border-radius: 12px; }}
    #appTitle {{ font-size: 15pt; font-weight: 600; }}
    #sectionLabel {{ color: {c['muted']}; font-size: 9pt; font-weight: 600; }}
    #fieldLabel {{ color: {c['muted']}; }}
    #hint, #footer {{ color: {c['muted']}; font-size: 9pt; }}
    #videoTitle {{ font-size: 11pt; font-weight: 600; }}
    #videoMeta, #infoMessage {{ color: {c['muted']}; }}
    #thumb {{ background: {c['thumb']}; border-radius: 8px; }}
    #status {{ color: {c['muted']}; }}
    #status[tone="error"] {{ color: {c['danger']}; }}
    #status[tone="success"] {{ color: {c['success']}; }}
    #banner {{ background: {c['soft']}; border-radius: 8px; }}

    QLineEdit {{
        background: {c['field']}; border: 1px solid {c['border']}; border-radius: 8px;
        padding: 7px 10px; selection-background-color: {c['accent']}; selection-color: {c['accent_text']};
    }}
    QLineEdit:focus {{ border-color: {c['accent']}; }}
    QLineEdit:read-only {{ color: {c['muted']}; }}
    QLineEdit:disabled {{ color: {c['disabled_text']}; }}

    QPushButton {{
        background: {c['soft']}; border: 1px solid transparent; border-radius: 8px; padding: 7px 14px;
    }}
    QPushButton:hover {{ background: {c['soft_hover']}; }}
    QPushButton:focus {{ border-color: {c['accent']}; }}
    QPushButton:disabled {{ color: {c['disabled_text']}; }}
    QPushButton#primary {{
        background: {c['accent']}; color: {c['accent_text']}; font-weight: 600; padding: 10px 22px; font-size: 11pt;
    }}
    QPushButton#primary:hover {{ background: {c['accent_hover']}; }}
    QPushButton#primary:disabled {{ background: {c['soft']}; color: {c['disabled_text']}; }}
    QPushButton#link {{
        background: transparent; color: {c['accent']}; padding: 2px 4px; border-radius: 4px;
    }}
    QPushButton#link:hover {{ text-decoration: underline; }}
    QPushButton#link:disabled {{ color: {c['disabled_text']}; }}

    QPushButton#segLeft, QPushButton#segRight {{
        background: {c['soft']}; padding: 7px 18px; border: 1px solid {c['border']};
    }}
    QPushButton#segLeft {{ border-top-right-radius: 0; border-bottom-right-radius: 0; border-right: none; }}
    QPushButton#segRight {{ border-top-left-radius: 0; border-bottom-left-radius: 0; }}
    QPushButton#segLeft:checked, QPushButton#segRight:checked {{
        background: {c['accent']}; color: {c['accent_text']}; border-color: {c['accent']}; font-weight: 600;
    }}
    QPushButton#segLeft:disabled, QPushButton#segRight:disabled {{ color: {c['disabled_text']}; }}

    QComboBox {{
        background: {c['field']}; border: 1px solid {c['border']}; border-radius: 8px; padding: 6px 10px;
        min-height: 20px;
        /* A plain drop-down list below the box, sized from its real rows. The style's default
           "popup over the box" guesses the height from the box's own font, which came out one
           row short (with scroll arrows) for the smaller language selector. */
        combobox-popup: 0;
    }}
    QComboBox:focus, QComboBox:on {{ border-color: {c['accent']}; }}
    QComboBox:disabled {{ color: {c['disabled_text']}; }}
    QComboBox::drop-down {{ border: none; width: 28px; }}
    QComboBox::down-arrow {{ image: url("{chevron}"); width: 12px; height: 12px; }}
    QComboBox QAbstractItemView {{
        background: {c['surface']}; border: 1px solid {c['border']}; outline: none; padding: 4px;
        selection-background-color: {c['accent']}; selection-color: {c['accent_text']};
    }}
    /* Needs the styled item delegate set on each combo box (see MainWindow._build). */
    QComboBox QAbstractItemView::item {{ padding: 5px 8px; min-height: 18px; border-radius: 4px; }}
    QComboBox QAbstractItemView::item:selected {{ background: {c['accent']}; color: {c['accent_text']}; }}
    QComboBox#compact {{ padding: 4px 8px; font-size: 9pt; }}
    QComboBox#compact QAbstractItemView {{ font-size: 9pt; }}

    QProgressBar {{
        background: {c['soft']}; border: none; border-radius: 4px; max-height: 8px; min-height: 8px;
    }}
    QProgressBar::chunk {{ background: {c['accent']}; border-radius: 4px; }}
    """


def apply(app: QApplication, theme: str) -> None:
    c = colors(theme)
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(c["bg"]))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(c["text"]))
    palette.setColor(QPalette.ColorRole.Base, QColor(c["field"]))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(c["soft"]))
    palette.setColor(QPalette.ColorRole.Text, QColor(c["text"]))
    palette.setColor(QPalette.ColorRole.Button, QColor(c["soft"]))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(c["text"]))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(c["accent"]))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor(c["accent_text"]))
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(c["muted"]))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(c["surface"]))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor(c["text"]))
    app.setPalette(palette)
    app.setStyleSheet(_stylesheet(c))
