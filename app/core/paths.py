"""Shared application root and profile path resolution."""
import sys
from pathlib import Path

def get_app_root() -> Path:
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]

APP_ROOT = get_app_root()

def resolve_profile_path(app_root: Path, profile_ref: str) -> Path:
    ref = Path(profile_ref)
    if ref.is_absolute():
        return ref
    direct = Path(app_root) / ref
    if direct.exists():
        return direct
    return Path(app_root) / 'Instruments' / 'drivers' / ref.name
