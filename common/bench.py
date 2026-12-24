"""Stateless role-based hardware session helper supporting multiple identical models."""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
from types import SimpleNamespace
import pyvisa
from common.visa_base import CYAN, GREEN, YELLOW, colorize
from drivers.ITECH_IT6412 import ITECH_IT6412
from drivers.Picotest_M3500A import Picotest_M3500A
from instrument_discovery import choose, scan

DRIVERS = {
    'IT6412': ITECH_IT6412,
    'M3500A': Picotest_M3500A,
}


def _resolve_address(
    role: str,
    spec: str | dict[str, str],
    devices: dict[str, dict[str, str]],
    used_addresses: set[str],
    rm,
    *,
    interactive: bool,
    input_fn=input,
) -> tuple[str, str]:
    """Resolve (model, live_visa_address) in memory without any config file."""
    if isinstance(spec, str):
        model, vendor, serial = spec.strip(), '', ''
    else:
        model = spec['model'].strip()
        vendor = spec.get('vendor', '').strip()
        serial = spec.get('serial', '').strip()

    if model not in DRIVERS:
        raise ValueError(f'No driver registered for model {model!r}')

    available = {
        addr: info
        for addr, info in devices.items()
        if addr not in used_addresses
        and info['model'].casefold() == model.casefold()
        and (not vendor or vendor.casefold() in info['vendor'].casefold())
    }
    if not available:
        raise RuntimeError(f'Role "{role}": no available {model} found')

    # 1. 有指定 serial 時直接精準配對
    if serial:
        by_serial = [
            addr for addr, info in available.items()
            if info['serial'].strip().casefold() == serial.casefold()
        ]
        if len(by_serial) != 1:
            raise RuntimeError(
                f'Role "{role}": expected 1 {model} with serial={serial!r}, found {len(by_serial)}'
            )
        return model, by_serial[0]

    # 2. 未配對候選只剩 1 台時直接自動綁定
    if len(available) == 1:
        return model, next(iter(available))

    # 3. 多台同型號且未指定 serial：互動選擇或拔插線確認
    if not interactive:
        raise RuntimeError(
            f'Role "{role}": {len(available)} {model} devices found; pass serial or enable interactive'
        )

    candidates = list(available.items())
    print(colorize(f'Multiple {model} detected. Select device for role "{role}":', YELLOW))
    for idx, (addr, info) in enumerate(candidates, start=1):
        sn_text = info['serial'] or 'NO_SERIAL'
        print(f'  {idx}. {colorize(addr, CYAN)} (serial={sn_text})')
    print('  u. Identify by unplugging communication cable')

    while True:
        choice = input_fn(f"[{colorize('Input', GREEN)}] Role {role} [1..{len(candidates)}/u]: ").strip().lower()
        if choice == 'u':
            addr, _ = choose(rm, model, vendor, prompt=input_fn)
            if addr in used_addresses:
                print(colorize(f'Address {addr} is already assigned to another role.', YELLOW))
                continue
            return model, addr
        if choice.isdigit():
            idx = int(choice) - 1
            if 0 <= idx < len(candidates):
                return model, candidates[idx][0]


@contextmanager
def open_bench(
    role_models: dict[str, str | dict[str, str]],
    *,
    interactive: bool = True,
    confirm: bool = True,
    input_fn=input,
):
    """Scan live VISA devices and bind them to logical role names in memory."""
    rm = pyvisa.ResourceManager()
    resolved: dict[str, tuple[str, str]] = {}
    used_addresses: set[str] = set()
    try:
        devices = scan(rm)
        for role, spec in role_models.items():
            model, addr = _resolve_address(
                role,
                spec,
                devices,
                used_addresses,
                rm,
                interactive=interactive,
                input_fn=input_fn,
            )
            used_addresses.add(addr)
            resolved[role] = (model, addr)
    finally:
        rm.close()

    for role, (model, addr) in resolved.items():
        print(f'{role} ({model}): {colorize(addr, CYAN)}')

    if confirm:
        reply = input_fn(f"[{colorize('Safety', YELLOW)}] Start output power [Y/N]?: ").strip().upper()
        if reply != 'Y':
            raise SystemExit('Cancelled; no output enabled')

    with ExitStack() as stack:
        opened: dict[str, object] = {}
        for role, (model, addr) in resolved.items():
            opened[role] = stack.enter_context(DRIVERS[model](addr))
        try:
            yield SimpleNamespace(**opened)
        finally:
            shutdown_errors: list[str] = []
            for role, inst in reversed(list(opened.items())):
                if hasattr(inst, 'emergency_off'):
                    try:
                        inst.emergency_off()
                    except Exception as exc:
                        shutdown_errors.append(f'{role}: {exc}')
            if shutdown_errors:
                raise RuntimeError('Output shutdown errors: ' + '; '.join(shutdown_errors))
