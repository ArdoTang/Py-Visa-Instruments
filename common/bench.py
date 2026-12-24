"""Shared hardware session helper for concise test scripts."""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
import pyvisa
from common.visa_base import CYAN, YELLOW, colorize
from drivers.ITECH_IT6412 import ITECH_IT6412
from drivers.Picotest_M3500A import Picotest_M3500A
from instrument_discovery import matches, scan


@contextmanager
def open_bench(*, confirm: bool = True, input_fn=input):
    rm = pyvisa.ResourceManager()
    try:
        devices = scan(rm)
    finally:
        rm.close()

    addrs: dict[str, str] = {}
    for model in ('IT6412', 'M3500A'):
        found = matches(devices, model)
        if len(found) != 1:
            raise RuntimeError(f'{model}: expected 1 device, found {len(found)}')
        addrs[model] = next(iter(found))

    print(f"IT6412: {colorize(addrs['IT6412'], CYAN)}")
    print(f"M3500A: {colorize(addrs['M3500A'], CYAN)}")
    if confirm:
        reply = input_fn(f"[{colorize('Safety', YELLOW)}] Start output power [Y/N]?: ").strip().upper()
        if reply != 'Y':
            raise SystemExit('Cancelled; no output enabled')

    with ExitStack() as stack:
        psu = stack.enter_context(ITECH_IT6412(addrs['IT6412']))
        dmm = stack.enter_context(Picotest_M3500A(addrs['M3500A']))
        try:
            yield psu, dmm
        finally:
            psu.emergency_off()
