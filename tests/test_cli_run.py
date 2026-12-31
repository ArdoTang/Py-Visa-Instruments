"""Offline unit tests for cli_run."""
import signal
import subprocess
import sys
import unittest
from pathlib import Path

import cli_run


class CliRunTests(unittest.TestCase):
    def test_zero_pyside6_dependency_on_import(self):
        root = Path(__file__).resolve().parents[1]
        proc = subprocess.run(
            [
                sys.executable,
                '-c',
                'import sys, cli_run; assert "PySide6" not in sys.modules',
            ],
            cwd=str(root),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_requires_confirm_and_formats_events(self):
        lines: list[str] = []

        def fake_exec(script_path, sn, stop, notify, confirm=False, app_root=None):
            if not confirm:
                raise PermissionError('Safety confirmation required')
            notify({
                'timestamp': '2026-12-31T12:00:00.000',
                'event': 'start',
                'script': 'Demo',
                'SN': sn,
            })
            return 'PASS', Path('exec.jsonl'), Path('out.csv')

        code_no_confirm = cli_run.run_cli(
            ['Scripts/TestScript/script_settings.json', '--sn', 'SN01'],
            executor=fake_exec,
            printer=lines.append,
        )
        self.assertEqual(code_no_confirm, 2)

        lines.clear()
        code_ok = cli_run.run_cli(
            ['Scripts/TestScript/script_settings.json', '--sn', 'SN01', '--confirm'],
            executor=fake_exec,
            printer=lines.append,
        )
        self.assertEqual(code_ok, 0)
        self.assertEqual(len(lines), 1)
        self.assertIn('START | Script: Demo | SN: SN01', lines[0])

    def test_sigint_sets_stop_event_and_restores_handler(self):
        before = signal.getsignal(signal.SIGINT)
        stop_seen = []
        lines: list[str] = []

        def fake_exec(script_path, sn, stop, notify, confirm=False, app_root=None):
            handler = signal.getsignal(signal.SIGINT)
            handler(signal.SIGINT, None)
            stop_seen.append(stop.is_set())
            return 'ERROR', Path('exec.jsonl'), None

        code = cli_run.run_cli(
            ['Scripts/TestScript/script_settings.json', '--sn', 'SN02', '--confirm'],
            executor=fake_exec,
            printer=lines.append,
        )
        self.assertEqual(code, 1)
        self.assertEqual(stop_seen, [True])
        self.assertIs(signal.getsignal(signal.SIGINT), before)


if __name__ == '__main__':
    unittest.main()
