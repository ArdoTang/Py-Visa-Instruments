"""Vendor-neutral interactive VISA instrument discovery (read-only *IDN?).

Run: python instrument_discovery.py --model IT6412 [--vendor ITECH]
Supports VISA-discovered ::INSTR resources. LAN SOCKET discovery requires
explicit resource configuration or separate network discovery.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import pyvisa
from common.visa_base import CYAN, GREEN, YELLOW, colorize


class DiscoveryError(RuntimeError):
    pass


def parse_idn(reply: str) -> tuple[str, str, str, str] | None:
    parts = [x.strip() for x in reply.strip().split(',', 3)]
    if len(parts) < 2 or not all(parts[:2]):
        return None
    return (parts + [''] * (4 - len(parts)))[:4]  # vendor, model, serial, firmware


def scan(rm, timeout_ms: int = 1500) -> dict[str, dict[str, str]]:
    result = {}
    for address in rm.list_resources():
        if not address.upper().endswith('::INSTR'):
            continue
        session = None
        try:
            session = rm.open_resource(address)
            session.timeout = timeout_ms
            parsed = parse_idn(session.query('*IDN?'))
            if parsed:
                result[address] = dict(zip(('vendor', 'model', 'serial', 'firmware'), parsed))
        except Exception as exc:
            print(f"{colorize('Skip', YELLOW)} {address}: {exc}")
        finally:
            if session is not None:
                try:
                    session.close()
                except Exception as exc:
                    print(f"{colorize('Close warning', YELLOW)} {address}: {exc}")
    return result


def matches(devices, model: str, vendor: str = ''):
    return {addr: info for addr, info in devices.items()
            if info['model'].casefold() == model.strip().casefold()
            and (not vendor or vendor.strip().casefold() in info['vendor'].casefold())}


def choose(rm, model: str, vendor: str = '', prompt=input, scan_fn=scan):
    before = matches(scan_fn(rm), model, vendor)
    if not before:
        raise DiscoveryError(f'No device found for vendor={vendor!r}, model={model!r}')
    for address, info in before.items():
        print(f'{colorize(address, CYAN)} | {info}')
    if len(before) == 1:
        return next(iter(before.items()))
    print(colorize('Multiple matching devices. Ensure outputs are safely OFF before unplugging.', YELLOW))
    prompt(f"[{colorize('Action', YELLOW)}] Unplug the COMMUNICATION cable of the device you want; press Enter... ")
    after = matches(scan_fn(rm), model, vendor)
    disappeared = set(before) - set(after)
    if len(disappeared) != 1:
        raise DiscoveryError(f'Expected exactly one disappeared address; got {len(disappeared)}')
    old_addr = next(iter(disappeared))
    old_info = before[old_addr]
    prompt(f"[{colorize('Action', YELLOW)}] Reconnect that device and press Enter to verify... ")
    restored = matches(scan_fn(rm), model, vendor)
    serial = old_info['serial'].strip()
    if serial:
        candidates = [(a, i) for a, i in restored.items()
                      if i['serial'].casefold() == serial.casefold()
                      and i['vendor'].casefold() == old_info['vendor'].casefold()]
    else:
        candidates = [(old_addr, restored[old_addr])] if old_addr in restored else []
    if len(candidates) != 1:
        raise DiscoveryError('Reconnected target could not be uniquely verified; nothing saved')
    return candidates[0]


def main():
    parser = argparse.ArgumentParser(description='Vendor-neutral VISA discovery')
    parser.add_argument('--model', help='Exact model, e.g. IT6412 or E36103A')
    parser.add_argument('--vendor', default='', help='Optional vendor substring')
    parser.add_argument('--output', default='selected_instrument.json')
    args = parser.parse_args()
    model = args.model or input(f"[{colorize('Input', GREEN)}] Model: ").strip()
    if not model:
        parser.error('Model is required')
    rm = pyvisa.ResourceManager()
    try:
        address, info = choose(rm, model, args.vendor)
    finally:
        rm.close()
    result = {'address': address, **info}
    Path(args.output).write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding='utf-8')
    print(f"{colorize('Selected', GREEN)}: {colorize(address, CYAN)}\n{colorize('Saved', GREEN)}: {args.output}")


if __name__ == '__main__':
    main()
