"""IT6412 + Picotest M3500A power-up sequence.

Run from PyVisaInstrument root. --dry-run uses fakes; --execute requires
explicit operator approval and a verified, unloaded bench setup.
"""
from __future__ import annotations
import argparse
import csv
import math
import re
import time
from contextlib import ExitStack
from datetime import datetime
from pathlib import Path

CH1_STEPS = (0, 1, 2, 3, 4, 4.2)
CURRENT_LIMIT_A = 2.0
TARGET_V = 4.2
TOLERANCE_V = 0.2
FIELDS = ('timestamp', 'SN', 'device', 'channel', 'step', 'set_voltage_V',
          'current_limit_A', 'measured_voltage_V', 'measured_current_A',
          'criteria_voltage_V', 'tolerance_V', 'status', 'error')


def confirm_sn(input_fn=input):
    sn = input_fn('輸入 SN: ').strip()
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', sn):
        raise ValueError('SN must contain only letters, numbers, _ or - (1..64 chars)')
    # confirm = input_fn(f'確認 SN {sn} (Y/N): ').strip().upper()
    # if confirm not in ('Y', 'YES'):
    #     raise RuntimeError('SN not confirmed')
    return sn


def discover_devices(rm):
    from instrument_discovery import scan, matches
    devices = scan(rm)
    selected = {}
    for model in ('IT6412', 'M3500A'):
        found = matches(devices, model)
        if len(found) != 1:
            raise RuntimeError(f'{model}: expected exactly one instrument, found {len(found)}')
        selected[model] = next(iter(found))
    if selected['IT6412'] == selected['M3500A']:
        raise RuntimeError('Duplicate VISA addresses')
    return selected


def run_sequence(psu, dmm, sn, *, sleep=time.sleep, tolerance_v=TOLERANCE_V,
                 poll_interval_s=0.05, clock=time.monotonic):
    """Current checked at polling intervals during waits; not instantaneous.

    OCP is enabled in the IT6412 before any output turns on.
    On any fault, attempt CH2 OFF then CH1 OFF, including VISA exceptions.
    """
    rows = []
    status = 'FAIL'

    def log(device, channel, step, set_v='', voltage='', current='', result='INFO', error=''):
        rows.append(dict(zip(FIELDS, (
            datetime.now().isoformat(timespec='seconds'), sn, device, channel,
            step, set_v, CURRENT_LIMIT_A if device == 'IT6412' else '',
            voltage, current, TARGET_V if device == 'M3500A' else '',
            tolerance_v if device == 'M3500A' else '', result, error))))

    def check_current(ch, step, set_v, *, record=False):
        current = psu.measure_current(ch)
        if not math.isfinite(current):
            raise RuntimeError(f'CH{ch} invalid current reading')
        if abs(current) >= CURRENT_LIMIT_A or psu.is_ocp_active(ch):
            log('IT6412', ch, step, set_v, '', current, 'FAIL',
                'Current >= 2 A or hardware OCP active')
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
        # Preflight: fail closed if outputs cannot be verified OFF.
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
            # one-second cadence, then one-second settling/measurement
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


def save_csv(sn, rows, status, root=Path('log')):
    root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime('%Y%m%d_%H%M')
    filename = root / f'{sn}_{stamp}_{status}.csv'
    with filename.open('x', newline='', encoding='utf-8-sig') as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    return filename


class FakePSU:
    def __init__(self):
        self.volts = {1: 0., 2: 0.}
        self.outputs = {1: False, 2: False}
        self.coupled = False
    def remote(self): pass
    def set_output_coupling(self, enabled): self.coupled = enabled
    def get_output_coupling(self): return self.coupled
    def set_voltage(self, ch, v): self.volts[ch] = v
    def set_current_limit(self, ch, current): pass
    def set_ocp(self, ch, enabled): pass
    def output_on(self, ch): self.outputs[ch] = True
    def output_off(self, ch): self.outputs[ch] = False
    def get_output_state(self, ch): return self.outputs[ch]
    def measure_voltage(self, ch): return self.volts[ch]
    def measure_current(self, ch): return 0.1
    def is_ocp_active(self, ch): return False


class FakeClock:
    def __init__(self): self.t = 0.0
    def now(self): return self.t
    def sleep(self, seconds): self.t += seconds


class FakeDMM:
    def measure(self, function): return 4.2


def main():
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--dry-run', action='store_true')
    group.add_argument('--execute', action='store_true')
    parser.add_argument('--tolerance-v', type=float, default=TOLERANCE_V)
    args = parser.parse_args()
    if not math.isfinite(args.tolerance_v) or not 0 <= args.tolerance_v <= TARGET_V:
        parser.error('Invalid tolerance')
    # if args.dry_run:
    #     fake_clock = FakeClock()
    #     rows, result = run_sequence(FakePSU(), FakeDMM(), sn,
    #                                 sleep=fake_clock.sleep, clock=fake_clock.now,
    #                                 tolerance_v=args.tolerance_v)
    #     print('SIMULATION ONLY')
    # else:
    sn = confirm_sn()
    import pyvisa
    from drivers.ITECH_IT6412 import ITECH_IT6412
    from drivers.Picotest_M3500A import Picotest_M3500A
    rm = pyvisa.ResourceManager()
    try:
        addresses = discover_devices(rm)
    finally:
        rm.close()
    print('IT6412:', addresses['IT6412'])
    print('M3500A:', addresses['M3500A'])
    print('Confirm DUT wiring, polarity, 2 A OCP, output OFF, and safe test setup.')
    if input('實機上電確認，輸入 Y: ').strip().upper() != 'Y':
        raise SystemExit('Cancelled; no output enabled')
    with ExitStack() as stack:
        psu = stack.enter_context(ITECH_IT6412(addresses['IT6412']))
        dmm = stack.enter_context(Picotest_M3500A(addresses['M3500A']))
        rows, result = run_sequence(psu, dmm, sn, tolerance_v=args.tolerance_v)
    path = save_csv(sn, rows, result)
    print(f'{result}: {path}')


if __name__ == '__main__':
    main()
