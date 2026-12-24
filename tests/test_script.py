"""IT6412 + Picotest M3500A power-up sequence test module.

Place at `tests/test_test_script.py` and invoke via root `main.py`.
"""
from __future__ import annotations

import math
import time
from datetime import datetime
from common.bench import open_bench
from common.visa_base import YELLOW, colorize

CH1_STEPS = (0, 1, 2, 3, 4, 4.2)
CURRENT_LIMIT_A = 2.0
TARGET_V = 4.2
TOLERANCE_V = 0.2
BENCH_LAYOUT = {
    'psu': 'IT6412',
    'dmm': 'M3500A',
}
FIELDS = (
    'timestamp',
    'SN',
    'device',
    'channel',
    'step',
    'set_voltage_V',
    'current_limit_A',
    'measured_voltage_V',
    'measured_current_A',
    'criteria_voltage_V',
    'tolerance_V',
    'status',
    'error',
)


def run_sequence(
    psu,
    dmm,
    sn: str,
    *,
    sleep=time.sleep,
    tolerance_v: float = TOLERANCE_V,
    poll_interval_s: float = 0.05,
    clock=time.monotonic,
):
    """Current checked at polling intervals during waits; not instantaneous.

    OCP is enabled in the IT6412 before any output turns on.
    On any fault, attempt CH2 OFF then CH1 OFF, including VISA exceptions.
    """
    rows = []
    status = 'FAIL'

    def log(
        device,
        channel,
        step,
        set_v='',
        voltage='',
        current='',
        result='INFO',
        error='',
    ):
        rows.append(
            dict(
                zip(
                    FIELDS,
                    (
                        datetime.now().isoformat(timespec='seconds'),
                        sn,
                        device,
                        channel,
                        step,
                        set_v,
                        CURRENT_LIMIT_A if device == 'IT6412' else '',
                        voltage,
                        current,
                        TARGET_V if device == 'M3500A' else '',
                        tolerance_v if device == 'M3500A' else '',
                        result,
                        error,
                    ),
                )
            )
        )

    def check_current(ch, step, set_v, *, record=False):
        current = psu.get_Current(ch)
        if not math.isfinite(current):
            raise RuntimeError(f'CH{ch} invalid current reading')
        if abs(current) >= CURRENT_LIMIT_A or psu.is_ocp_active(ch):
            log(
                'IT6412',
                ch,
                step,
                set_v,
                '',
                current,
                'FAIL',
                'Current >= 2 A or hardware OCP active',
            )
            raise RuntimeError(f'CH{ch} current limit / OCP triggered')
        if record:
            voltage = psu.get_Voltage(ch)
            if not math.isfinite(voltage):
                raise RuntimeError(f'CH{ch} invalid voltage reading')
            log('IT6412', ch, step, set_v, voltage, current)

    active = set()

    def wait_checked(seconds, step, set_v):
        deadline = clock() + seconds
        while True:
            for ch in sorted(active):
                check_current(ch, step, set_v)
            remaining = deadline - clock()
            if remaining <= 0:
                break
            sleep(min(poll_interval_s, remaining))

    try:
        psu.remote()
        psu.set_output_coupling(False)
        if psu.get_output_coupling():
            raise RuntimeError('Output coupling is still enabled')
        for ch in (2, 1):
            psu.off(ch)
            if psu.get_output_state(ch):
                raise RuntimeError(f'CH{ch} could not be verified OFF')
        for ch in (1, 2):
            psu.set_Voltage(ch, 0)
            psu.set_Current(ch, CURRENT_LIMIT_A)
            psu.set_ocp(ch, True)
        psu.on(1)
        active.add(1)
        for voltage in CH1_STEPS[1:]:
            wait_checked(1, 'CH1_PRE_STEP', voltage)
            psu.set_Voltage(1, voltage)
            wait_checked(1, 'CH1_SETTLE', voltage)
            check_current(1, 'CH1_RAMP', voltage, record=True)
        psu.set_Voltage(2, TARGET_V)
        psu.on(2)
        active.add(2)
        wait_checked(1, 'CH2_SETTLE', TARGET_V)
        check_current(2, 'CH2_ON', TARGET_V, record=True)
        wait_checked(1, 'DMM_SETTLE', TARGET_V)
        dmm.setMode('VDC')
        measured = dmm.get()
        if not math.isfinite(measured):
            raise RuntimeError('DMM invalid voltage')
        status = 'PASS' if abs(measured - TARGET_V) <= tolerance_v + 1e-9 else 'FAIL'
        log('M3500A', '', 'DMM_DC_VOLTAGE', voltage=measured, result=status)
    except Exception as exc:
        log('SYSTEM', '', 'ABORT', result='FAIL', error=str(exc))
        status = 'FAIL'
    finally:
        for ch in (2, 1):
            try:
                psu.off(ch)
                if psu.get_output_state(ch):
                    raise RuntimeError('Output still ON')
            except Exception as exc:
                log('SYSTEM', ch, 'SHUTDOWN_ERROR', result='FAIL', error=str(exc))
                status = 'FAIL'
    return rows, status


def run_test(sn: str, *, tolerance_v: float = TOLERANCE_V, input_fn=input):
    """Discover hardware via stateless open_bench(), confirm safety, and run."""
    print(colorize('Confirm DUT wiring, polarity, 2 A OCP, output OFF, and safe test setup.', YELLOW))
    with open_bench(BENCH_LAYOUT, confirm=True, input_fn=input_fn) as bench:
        return run_sequence(bench.psu, bench.dmm, sn, tolerance_v=tolerance_v)
