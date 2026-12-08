"""
The profile bank: one JSON file per FFB setup in the bank/ folder, e.g.
bank/F125-PC.json. The file name (without .json) is the profile's name.

File format (keys starting with "_" are ignored, settings may be left out):

    {
      "_notes": "F1 25 (PC)",
      "master_gain": 90,          // 0-100
      "rotation_angle": 900,      // 140-1080
      "mode": "EXTREME",          // option text as shown in the panel
      ...
    }

See SETTINGS in panel.py for every key.
"""

import json
from pathlib import Path

from panel import SETTINGS

BANK_DIR = Path(__file__).resolve().parent / "bank"
BAD_NAME_CHARS = set('\\/:*?"<>|')


class BankError(Exception):
    """A problem with a bank file; the message is meant to be shown as is."""


def names():
    """Names of all profiles in the bank, sorted (case-insensitive)."""
    if not BANK_DIR.exists():
        return []
    return sorted((p.stem for p in BANK_DIR.glob("*.json")), key=str.lower)


def path_of(name):
    return BANK_DIR / f"{name}.json"


def check_name(name):
    name = name.strip()
    if name.lower().endswith(".json"):
        name = name[:-5]
    if not name or any(c in BAD_NAME_CHARS for c in name):
        raise BankError(f'"{name}" can\'t be used as a file name (avoid \\ / : * ? " < > |).')
    return name


def problems(values):
    """List what's wrong with a profile's settings (empty list if fine).
    Choice values are checked later, against the options the panel shows."""
    errors = []
    for key, value in values.items():
        if key not in SETTINGS:
            errors.append(f'unknown setting "{key}"')
            continue
        kind = SETTINGS[key][1]
        if kind == "slider" and not (type(value) is int and 0 <= value <= 100):
            errors.append(f"{key} must be a whole number 0-100, not {value!r}")
        elif kind == "angle" and not (type(value) is int and 140 <= value <= 1080):
            errors.append(f"{key} must be a whole number 140-1080, not {value!r}")
        elif kind == "choice" and not isinstance(value, str):
            errors.append(f'{key} must be text such as "MID", not {value!r}')
    return errors


def load(name):
    """Return (settings, note) for a bank profile. Raises BankError."""
    path = path_of(check_name(name))
    if not path.exists():
        raise BankError(f'There is no "{path.name}" in the bank.')
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise BankError(f"{path.name} is not valid JSON (line {e.lineno}: {e.msg}).")
    if not isinstance(data, dict):
        raise BankError(f"{path.name} should contain one {{...}} object.")
    values = {k: v for k, v in data.items() if not k.startswith("_")}
    errors = problems(values)
    if errors:
        raise BankError(f"{path.name} has problems:\n  " + "\n  ".join(errors))
    if not values:
        raise BankError(f"{path.name} has no settings in it.")
    return values, data.get("_notes", "")


def save(name, values, note="", overwrite=False):
    """Write a profile to bank/<name>.json. Returns the path."""
    name = check_name(name)
    path = path_of(name)
    if path.exists() and not overwrite:
        raise BankError(f'"{path.name}" already exists.')
    BANK_DIR.mkdir(exist_ok=True)
    data = ({"_notes": note} if note else {}) | values
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path
