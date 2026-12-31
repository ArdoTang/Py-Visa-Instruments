"""Lightweight headless CLI runner reusing sequence_engine and log_formatter."""
from __future__ import annotations

import argparse
import signal
import sys
import threading
from pathlib import Path
from typing import Callable, Sequence

from app.core.paths import APP_ROOT
from app.core.sequence_engine import execute
from app.gui.log_formatter import display


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description='Run a PyVisaInstrument sequence without PySide6.',
    )
    parser.add_argument(
        'script',
        help='Path to script_settings.json or its containing folder.',
    )
    parser.add_argument(
        '--sn',
        required=True,
        help='Device serial number (letters, digits, underscore, hyphen; max 64 chars).',
    )
    parser.add_argument(
        '--confirm',
        action='store_true',
        help='Confirm hardware wiring, polarity, limits, and safe power sequencing.',
    )
    parser.add_argument(
        '--detail',
        action='store_true',
        help='Print detailed JSON event payloads alongside formatted log lines.',
    )
    parser.add_argument(
        '--app-root',
        type=Path,
        default=None,
        help='Optional application root containing Instruments/instruments.json.',
    )
    return parser


def _validate_sn(sn: str) -> str:
    cleaned = sn.strip()
    if not cleaned or len(cleaned) > 64 or not all(c.isalnum() or c in '_-' for c in cleaned):
        raise ValueError('SN required (letters/numbers/_/-, max 64)')
    return cleaned


def run_cli(
    argv: Sequence[str] | None = None,
    *,
    executor: Callable = execute,
    printer: Callable[[str], None] = print,
) -> int:
    args = build_parser().parse_args(list(argv) if argv is not None else None)
    sn = _validate_sn(args.sn)
    stop_event = threading.Event()

    def handle_sigint(_signum, _frame):
        stop_event.set()
        printer('SIGINT received; stopping sequence and triggering reverse shutdown...')

    previous_handler = None
    registered = False
    if threading.current_thread() is threading.main_thread():
        previous_handler = signal.getsignal(signal.SIGINT)
        signal.signal(signal.SIGINT, handle_sigint)
        registered = True

    try:
        status, _events_path, _csv_path = executor(
            Path(args.script),
            sn,
            stop_event,
            lambda record: printer(display(record, detail=args.detail)),
            confirm=args.confirm,
            app_root=args.app_root or APP_ROOT,
        )
    except PermissionError as exc:
        printer(f'ERROR: {exc}')
        return 2
    finally:
        if registered:
            signal.signal(signal.SIGINT, previous_handler)

    return 0 if status in ('PASS', 'N/A') else 1


def main() -> None:
    raise SystemExit(run_cli())


if __name__ == '__main__':
    main()
