"""Translation tables. Every string the user sees comes through ``tr``."""

from __future__ import annotations

from . import en, zh_TW

TABLES: dict[str, dict[str, str]] = {"zh_TW": zh_TW.STRINGS, "en": en.STRINGS}
LANGUAGES: tuple[str, ...] = tuple(TABLES)
FALLBACK = "en"

_current = FALLBACK


def language_for_locale(locale_name: str) -> str:
    """Map a system locale such as 'zh_TW' or 'en_US' to a supported language."""
    return "zh_TW" if (locale_name or "").lower().startswith("zh") else "en"


def set_language(code: str) -> None:
    global _current
    _current = code if code in TABLES else FALLBACK


def language() -> str:
    return _current


def tr(key: str, **values) -> str:
    text = TABLES[_current].get(key) or TABLES[FALLBACK].get(key) or key
    return text.format(**values) if values else text
