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
import sys
from pathlib import Path

from fields import SETTINGS


def _app_dir():
    """The folder the tool lives in. As a one-file exe, the code itself runs
    from a temporary unpack folder that is deleted on exit, so use the exe's
    own folder instead (keeps bank/ and settings.json next to the exe)."""
    if getattr(sys, "frozen", False):  # set by PyInstaller
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


APP_DIR = _app_dir()
DEFAULT_FOLDER = APP_DIR / "bank"
_folder = DEFAULT_FOLDER
BAD_NAME_CHARS = set('\\/:*?"<>|')


class BankError(Exception):
    """A problem with a bank file; the message is meant to be shown as is."""


def folder():
    """The bank folder in use."""
    return _folder


def set_folder(path):
    """Use another folder as the bank (the window lets the user choose one)."""
    global _folder
    path = Path(path)
    if not path.is_dir():
        raise BankError(f"{path} is not a folder.")
    _folder = path


def names():
    """Names of all profiles in the bank, sorted (case-insensitive)."""
    if not _folder.exists():
        return []
    return sorted((p.stem for p in _folder.glob("*.json")), key=str.lower)


def path_of(name):
    return _folder / f"{name}.json"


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
    """Write a profile to <bank folder>/<name>.json. Returns the path."""
    name = check_name(name)
    path = path_of(name)
    if path.exists() and not overwrite:
        raise BankError(f'"{path.name}" already exists.')
    _folder.mkdir(exist_ok=True)
    data = ({"_notes": note} if note else {}) | values
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


# ---------------------------------------------------------------- matching

def differences(panel_values, file_values):
    """Settings where a file differs from what a profile holds. Settings the
    file leaves out don't count (loading it would leave them alone)."""
    return [k for k, v in file_values.items() if panel_values.get(k) != v]


def find_matches(panel_values):
    """Compare one profile's values against every bank file.

    Returns (matches, closest, broken):
      matches: names of files that match exactly
      closest: (name, number_of_differences) of the nearest non-matching
               file, or None if the bank has no usable files
      broken:  {name: error message} for files that couldn't be read
    """
    matches, scored, broken = [], [], {}
    for name in names():
        try:
            values, _note = load(name)
        except BankError as e:
            broken[name] = str(e)
            continue
        n = len(differences(panel_values, values))
        if n == 0:
            matches.append(name)
        else:
            scored.append((n, name))
    closest = None
    if scored:
        n, name = min(scored, key=lambda s: (s[0], s[1].lower()))  # fewest differences
        closest = (name, n)
    return matches, closest, broken


def compare_rows(panel_values, file_values):
    """One row per setting: (key, profile value, file value, status).
    status is "same", "different" or "not in file"."""
    rows = []
    for key in SETTINGS:
        if key not in file_values:
            rows.append((key, panel_values.get(key), None, "not in file"))
        else:
            same = panel_values.get(key) == file_values[key]
            rows.append((key, panel_values.get(key), file_values[key], "same" if same else "different"))
    return rows