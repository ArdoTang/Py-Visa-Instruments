"""IT6412 + Picotest M3500A power-up sequence test module.

Place at `tests/test_test_script.py` and invoke via root `main.py`.
"""
from __future__ import annotations

import math
import time
from contextlib import ExitStack
from datetime import datetime
from common.visa_base import CYAN, YELLOW, colorize

CH1_STEPS = (0, 1, 2, 3, 4, 4.2)
CURRENT_LIMIT_A = 2.0
TARGET_V = 4.2
TOLERANCE_V = 0.2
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


def discover_devices(rm) -> dict[str, str]:
    from instrument_discovery import matches, scan

    devices = scan(rm)
    selected = {}
    for model in ('IT6412', 'M3500A'):
        found = matches(devices, model)
        if len(found) != 1:
            raise RuntimeError(
                f'{model}: expected exactly one instrument, found {len(found)}'
            )
        selected[model] = next(iter(found))
    if selected['IT6412'] == selected['M3500A']:
        raise RuntimeError('Duplicate VISA addresses')
    return selected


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
        current = psu.measure_current(ch)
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
            voltage = psu.measure_voltage(ch)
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
            psu.output_off(ch)
            if psu.get_output_state(ch):
                raise RuntimeError(f'CH{ch} could not be verified OFF')
        for ch in (1, 2):
            psu.set_voltage(ch, 0)
            psu.set_current_limit(ch, CURRENT_LIMIT_A)
            psu.set_ocp(ch, True)
        psu.output_on(1)
        active.add(1)
        for voltage in CH1_STEPS[1:]:
            wait_checked(1, 'CH1_PRE_STEP', voltage)
            psu.set_voltage(1, voltage)
            wait_checked(1, 'CH1_SETTLE', voltage)
            check_current(1, 'CH1_RAMP', voltage, record=True)
        psu.set_voltage(2, TARGET_V)
        psu.output_on(2)
        active.add(2)
        wait_checked(1, 'CH2_SETTLE', TARGET_V)
        check_current(2, 'CH2_ON', TARGET_V, record=True)
        wait_checked(1, 'DMM_SETTLE', TARGET_V)
        measured = dmm.measure('voltage_dc')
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
                psu.output_off(ch)
                if psu.get_output_state(ch):
                    raise RuntimeError('Output still ON')
            except Exception as exc:
                log('SYSTEM', ch, 'SHUTDOWN_ERROR', result='FAIL', error=str(exc))
                status = 'FAIL'
    return rows, status


def run_test(sn: str, *, tolerance_v: float = TOLERANCE_V, input_fn=input):
    """Discover hardware, confirm bench safety, and execute test sequence."""
    import pyvisa
    from drivers.ITECH_IT6412 import ITECH_IT6412
    from drivers.Picotest_M3500A import Picotest_M3500A

    rm = pyvisa.ResourceManager()
    try:
        addresses = discover_devices(rm)
    finally:
        rm.close()
    print(f"IT6412: {colorize(addresses['IT6412'], CYAN)}")
    print(f"M3500A: {colorize(addresses['M3500A'], CYAN)}")
    print(colorize('Confirm DUT wiring, polarity, 2 A OCP, output OFF, and safe test setup.', YELLOW))
    if input_fn(f"[{colorize('Safety', YELLOW)}] Start output power[Y/N]?: ").strip().upper() != 'Y':
        raise SystemExit('Cancelled; no output enabled')
    with ExitStack() as stack:
        psu = stack.enter_context(ITECH_IT6412(addresses['IT6412']))
        dmm = stack.enter_context(Picotest_M3500A(addresses['M3500A']))
        return run_sequence(psu, dmm, sn, tolerance_v=tolerance_v)
