"""Lightweight JSON-based UI translation helper."""
import json
import sys
from pathlib import Path
from PySide6.QtCore import QSettings

def _resolve_locales_dir() -> Path:
    if getattr(sys, 'frozen', False):
        exe_dir = Path(sys.executable).resolve().parent
        external = exe_dir / 'locales'
        if external.is_dir():
            return external
        return Path(getattr(sys, '_MEIPASS', exe_dir)) / 'app' / 'gui' / 'locales'
    return Path(__file__).resolve().parent

LOCALES_DIR = _resolve_locales_dir()
LANGUAGES_DIR = LOCALES_DIR / 'languages'
LANGUAGES_FILE = LOCALES_DIR / 'Languages_List.json'

def _load_languages() -> dict[str, str]:
    if LANGUAGES_FILE.is_file():
        try:
            data = json.loads(LANGUAGES_FILE.read_text(encoding='utf-8'))
            if isinstance(data, dict) and data:
                return {str(k): str(v) for k, v in data.items()}
        except Exception:
            pass
    return {'en': 'English'}

AVAILABLE_LANGUAGES: dict[str, str] = _load_languages()

_current_lang = 'en'
_table: dict[str, str] = {}
_fallback: dict[str, str] = {}

def _load_locale(code: str) -> dict[str, str]:
    path = LANGUAGES_DIR / f'{code}.json'
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding='utf-8'))
    return data if isinstance(data, dict) else {}

def init_language() -> str:
    global _fallback, AVAILABLE_LANGUAGES
    AVAILABLE_LANGUAGES = _load_languages()
    _fallback = _load_locale('en')
    default_code = 'en' if 'en' in AVAILABLE_LANGUAGES else next(iter(AVAILABLE_LANGUAGES))
    saved = str(
        QSettings('InstrumentAutomationStudio', 'GUI').value('ui_language', default_code)
    )
    return set_language(saved if saved in AVAILABLE_LANGUAGES else default_code)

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
