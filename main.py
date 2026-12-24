"""Unified entry point for instrument automation tests.

Place at project root (`main.py`). Automatically discovers test modules under
`tests/*.py` that expose `FIELDS` and `run_test(sn, **options)`.
"""
from __future__ import annotations

import argparse
import csv
import importlib
import re
import sys
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from common.visa_base import CYAN, GREEN, RED, YELLOW, colorize

TESTS_DIR = PROJECT_ROOT / 'tests'
LOG_DIR = PROJECT_ROOT / 'log'

def load_tests(tests_dir: Path = TESTS_DIR) -> dict[str, object]:
    """Scan `tests/*.py` and load modules exposing `FIELDS` and `run_test`."""
    modules: dict[str, object] = {}
    if not tests_dir.exists():
        return modules
    for path in sorted(tests_dir.glob('*.py')):
        if path.name.startswith('_'):
            continue
        mod = importlib.import_module(f'tests.{path.stem}')
        if callable(getattr(mod, 'run_test', None)) and hasattr(mod, 'FIELDS'):
            modules[path.stem] = mod
    return modules

def select_test(
    tests: dict[str, object],
    requested: str | None = None,
    input_fn=input,
) -> tuple[str, object]:
    if not tests:
        raise RuntimeError(f'No valid test modules found in {TESTS_DIR}')
    if requested is not None:
        if requested not in tests:
            available = ', '.join(tests)
            raise ValueError(f'Unknown test "{requested}". Available: {available}')
        return requested, tests[requested]
    names = list(tests)
    while True:
        print(colorize('Available Test Scripts:', CYAN))
        for idx, name in enumerate(names, start=1):
            print(f'  {colorize(f"{idx}. {name}", YELLOW)}')
        choice = input_fn(f"[{colorize('Input', GREEN)}] A item number or script Name: ").strip()
        if choice.isdigit():
            index = int(choice) - 1
            if 0 <= index < len(names):
                name = names[index]
                return name, tests[name]
        if choice in tests:
            return choice, tests[choice]
        input_fn(
            f"\n{colorize(f'Invalid test selection: {choice}', RED)}，"
            f'請輸入 1...{len(names)} 或測試名稱。Press Enter to continue.'
        )


def confirm_sn(input_fn=input) -> str:
    sn = input_fn(f"[{colorize('Input', GREEN)}] Scan SN barcode: ").strip()
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', sn):
        raise ValueError('SN must contain only letters, numbers, _ or - (1..64 chars)')
    return sn


def parse_options(items: list[str]) -> dict[str, object]:
    options: dict[str, object] = {}
    for item in items:
        if '=' not in item:
            raise ValueError(f'Option must be key=value: {item}')
        key, raw = item.split('=', 1)
        key = key.strip()
        if not key:
            raise ValueError(f'Empty option key: {item}')
        try:
            value: object = float(raw) if ('.' in raw or 'e' in raw.lower()) else int(raw)
        except ValueError:
            value = raw
        options[key] = value
    return options


def save_csv(
    sn: str,
    rows: list[dict],
    status: str,
    fieldnames: tuple[str, ...] | list[str],
    root: Path = LOG_DIR,
) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    prefix = f'{sn}_' if sn else ''
    filename = root / f'{prefix}{stamp}_{status}.csv'
    with filename.open('x', newline='', encoding='utf-8-sig') as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    return filename


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--test', help='Test module name under tests/ (without .py)')
    parser.add_argument(
        '--opt',
        action='append',
        default=[],
        metavar='KEY=VALUE',
        help='Optional keyword argument forwarded to run_test()',
    )
    args = parser.parse_args()

    tests = load_tests()
    _, test_mod = select_test(tests, requested=args.test)
    options = parse_options(args.opt)
    sn = confirm_sn() if getattr(test_mod, 'REQUIRE_SN', True) else ''

    rows, result = test_mod.run_test(sn, **options)
    path = save_csv(sn, rows, result, test_mod.FIELDS)
    badge = colorize(result, GREEN if result == 'PASS' else RED)
    print(f'{badge}: {colorize(path, CYAN)}')


if __name__ == '__main__':
    main()
