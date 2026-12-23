# IT6412 provisional PyVISA driver scaffold

## Files
- `visa_base.py`: supplied shared base class, unchanged.
- `ITECH_IT6412.py`: subclass, validation, deliberately disabled device-specific methods.
- `test_ITECH_IT6412.py`: mock-only tests.
- `example_IT6412.py`: connection-only example.

## Status
- USB/GPIB/LAN: VISA address is passed unchanged to the base class. Actual interface availability and backend support are **not** verified.
- CH1 and CH2: channel input validation implemented. No channel-specific SCPI verified.
- 0..9 V, 0..<5 A: user operating envelope, **not** official instrument specifications.
- OVP/OCP and emergency shutdown: API placeholders only. They raise `UnsupportedCommandError` and **cannot protect hardware**.
- `identify`, measurement, output controls: placeholders only; no model-specific commands transmitted.
- `write/read/query`, connect/close, timeout, errors: inherited from `visa_base.py`.

## Dependencies
Python 3.10+ (base uses `|` union types), `pyvisa`, `pytest` for tests, compatible installed VISA backend for actual connection.

```sh
python -m pip install -r requirements_IT6412.txt
python -m pytest -q test_ITECH_IT6412.py
```

## Traceability / missing evidence
| Feature | SCPI | Status |
|---|---|---|
| Channel selection | unknown | official manual required |
| Voltage/current setting | unknown | official manual required |
| Voltage/current measurement | unknown | official manual required |
| Per-channel output OFF | unknown | official manual required |
| OVP/OCP | unknown | official manual required |
| Response formats and firmware differences | unknown | official manual required |

A third-party summary mentioning IT6412 is **not** a substitute for ITECH official programming documentation:
https://github.com/jvanderberg/visa-ts/blob/main/docs/drivers/psu/itech_it6000_scpi_reference.md

Do not use this scaffold for live power sequencing until commands, device ratings, protection behavior and shutdown semantics are verified on the target firmware.
