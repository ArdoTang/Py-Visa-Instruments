from __future__ import annotations

REQUIRE_SN = False
FIELDS = ('timestamp', 'item', 'reading', 'unit', 'result')


def run_test(sn: str = '', **options) -> tuple[list[dict], str]:
    rows = [
        {
            'timestamp': '2026-12-24T15:10:00',
            'item': 'DMM_DCV',
            'reading': 3.301,
            'unit': 'V',
            'result': 'PASS',
        }
    ]
    return rows, 'PASS'
