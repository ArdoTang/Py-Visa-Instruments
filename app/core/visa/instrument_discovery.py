"""Vendor-neutral VISA instrument discovery (read-only *IDN?)."""
from __future__ import annotations

class DiscoveryError(RuntimeError):
    pass

def parse_idn(reply: str) -> tuple[str, str, str, str] | None:
    parts = [x.strip() for x in reply.strip().split(',', 3)]
    if len(parts) < 2 or not all(parts[:2]):
        return None
    return (parts + [''] * (4 - len(parts)))[:4]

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
            print(f'Skip {address}: {exc}')
        finally:
            if session is not None:
                try:
                    session.close()
                except Exception as exc:
                    print(f'Close warning {address}: {exc}')
    return result

def matches(devices, model: str, vendor: str = ''):
    return {
        addr: info
        for addr, info in devices.items()
        if info['model'].casefold() == model.strip().casefold()
        and (not vendor or vendor.strip().casefold() in info['vendor'].casefold())
    }
