from __future__ import annotations

from common.bench import open_bench

REQUIRE_SN = True
FIELDS = ('SN', 'psu1_v', 'dmm_v', 'result')


def run_test(sn: str = '', **options) -> tuple[list[dict], str]:
    with open_bench() as (psu, dmm):
        psu.set_Voltage(1, 4.2)  # ch1, 4.2V
        psu.set_Current(1, 2)    # ch1, 2A
        psu.set_ocp(1, True)
        psu.on(1)

        psu1_v = psu.get_Voltage(1)  # get Ch1 voltage
        dmm.setMode('VDC')
        voltage = dmm.get()

    ok = abs(voltage - 4.2) <= 0.2
    rows = [{'SN': sn, 'psu1_v': psu1_v, 'dmm_v': voltage, 'result': 'PASS' if ok else 'FAIL'}]
    return rows, ('PASS' if ok else 'FAIL')
