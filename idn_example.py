"""Usage: python idn_example.py 'TCPIP0::192.168.1.100::inst0::INSTR' [@py]"""
import argparse
from visa_base import VisaInstrument, InstrumentError


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('address', help='VISA resource name')
    parser.add_argument('backend', nargs='?', default=None, help='e.g. @py')
    args = parser.parse_args()
    instrument = VisaInstrument(args.address, backend=args.backend, timeout_ms=5000)
    try:
        print('Resources:', instrument.list_resources())
        with instrument as dev:
            print('IDN:', dev.query('*IDN?').strip())
    except InstrumentError as exc:
        parser.exit(1, f'Instrument error: {exc}\n')
    finally:
        instrument.close()


if __name__ == '__main__':
    main()
