import json
from pathlib import Path

from drivers.ITECH_IT6412 import ITECH_IT6412

BASE_DIR = Path(__file__).resolve().parent

config_path = BASE_DIR / "selected_instrument.json"

with config_path.open("r", encoding="utf-8") as f:
    instrument = json.load(f)

if instrument["model"].upper() != "IT6412":
    raise ValueError("Selected instrument is not IT6412")

address = instrument["address"]

with ITECH_IT6412(address) as psu:
    print(psu.identify())