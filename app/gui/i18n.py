"""Lightweight JSON-based UI translation helper."""
import json, sys
from pathlib import Path
from PySide6.QtCore import QSettings

LOCALES_DIR = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parents[2])) / 'app' / 'gui' / 'locales'
AVAILABLE_LANGUAGES = {
    'en': 'English',
    'zh_TW': '繁體中文',
    'vi': 'Tiếng Việt',
    'id': 'Bahasa Indonesia',
}

_current_lang = 'en'
_table: dict[str, str] = {}
_fallback: dict[str, str] = {}


def _load_locale(code: str) -> dict[str, str]:
    path = LOCALES_DIR / f'{code}.json'
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding='utf-8'))
    return data if isinstance(data, dict) else {}


def init_language() -> str:
    global _fallback
    _fallback = _load_locale('en')
    saved = str(
        QSettings('InstrumentAutomationStudio', 'GUI').value('ui_language', 'en')
    )
    return set_language(saved if saved in AVAILABLE_LANGUAGES else 'en')


def set_language(code: str) -> str:
    global _current_lang, _table
    target = code if code in AVAILABLE_LANGUAGES else 'en'
    _current_lang = target
    _table = _load_locale(target)
    QSettings('InstrumentAutomationStudio', 'GUI').setValue('ui_language', target)
    return target


def current_language() -> str:
    return _current_lang


def tr(key: str, default: str | None = None, **kwargs) -> str:
    text = _table.get(key) or _fallback.get(key) or default or key
    if kwargs:
        try:
            return text.format(**kwargs)
        except KeyError:
            return text
    return text
