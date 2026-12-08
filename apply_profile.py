"""
Fill a saved FFB profile into profile 3 of My Thrustmaster Panel, or save
what the panel shows as a new profile.

    python apply_profile.py                 # pick a profile from a list
    python apply_profile.py "F125-PC"       # apply one by name
    python apply_profile.py --list          # just list profiles
    python apply_profile.py --save NAME     # save the panel's current values

Before running: open the panel, go to T598 Settings, select profile 3.

This script never clicks APPLY. It fills in the controls by keyboard and
checks them; you review and click APPLY yourself (that is what writes to the
wheel). To throw away what it filled in, click LOAD FROM DEVICE.

Keep the panel in front while it runs: keystrokes go to the front window.
"""

import argparse
import json
import sys
from pathlib import Path

from panel import SETTINGS, Panel, PanelError

PROFILES_FILE = Path(__file__).resolve().parent / "profiles.json"
TARGET_SLOT = "3"  # the only panel profile this tool ever fills in


# ---------------------------------------------------------------- profiles file

def load_profiles(path):
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def settings_of(profile):
    """Profile entries without the "_notes"-style keys."""
    return {k: v for k, v in profile.items() if not k.startswith("_")}


def validate(name, profile):
    """Catch typos before touching the panel. Choice values are checked later
    against the options the panel actually shows."""
    errors = []
    for key, value in settings_of(profile).items():
        if key not in SETTINGS:
            errors.append(f"unknown setting '{key}' (known: {', '.join(SETTINGS)})")
            continue
        kind = SETTINGS[key][1]
        if kind == "slider" and not (isinstance(value, int) and 0 <= value <= 100):
            errors.append(f"{key} must be a whole number 0-100, got {value!r}")
        elif kind == "angle" and not (isinstance(value, int) and 140 <= value <= 1080):
            errors.append(f"{key} must be a whole number 140-1080, got {value!r}")
        elif kind == "choice" and not isinstance(value, str):
            errors.append(f'{key} must be a string such as "MID", got {value!r}')
    if errors:
        raise SystemExit(f'Profile "{name}" has problems:\n  ' + "\n  ".join(errors))


def pick(profiles):
    names = list(profiles)
    if not names:
        raise SystemExit(f"No profiles in {PROFILES_FILE.name}. Save one with --save NAME.")
    for i, n in enumerate(names, 1):
        note = profiles[n].get("_notes", "")
        print(f"  {i:2}. {n}" + (f"  - {note}" if note else ""))
    choice = input("Profile number (Enter to cancel): ").strip()
    if not choice:
        sys.exit(0)
    if not choice.isdigit() or not 1 <= int(choice) <= len(names):
        raise SystemExit("Not a valid number.")
    return names[int(choice) - 1]


def confirm(question, default_yes=False):
    hint = "[Y/n]" if default_yes else "[y/N]"
    answer = input(f"{question} {hint} ").strip().lower()
    return answer in ("y", "yes") or (default_yes and answer == "")


def open_panel():
    """Find the panel and make sure profile 3 is the one on screen."""
    p = Panel()
    if p.slot() != TARGET_SLOT:
        raise PanelError(f"Profile {p.slot()} is selected in the panel. "
                         f"Select profile {TARGET_SLOT} and run again.")
    return p


# ---------------------------------------------------------------- commands

def cmd_apply(profiles, name):
    if name not in profiles:
        raise SystemExit(f'No profile "{name}". Have: {", ".join(profiles)}')
    validate(name, profiles[name])
    target = settings_of(profiles[name])
    p = open_panel()

    print(f'\nFilling "{name}" into panel profile {TARGET_SLOT}. Keep the panel in front...')
    p.bring_to_front()
    # MODE first: it may be a preset that changes other settings.
    for key in sorted(target, key=lambda k: k != "mode"):
        p.set(key, target[key], TARGET_SLOT)

    actual = p.read_all()
    bad = [k for k in target if actual[k] != target[k]]
    print(f"\n  {'setting':16} {'wanted':>10} {'panel':>10}")
    for key in target:
        mark = "ok" if key not in bad else "<-- MISMATCH"
        print(f"  {key:16} {target[key]!s:>10} {actual[key]!s:>10}  {mark}")
    missing = [k for k in SETTINGS if k not in target]
    if missing:
        print(f"\n  (not in this profile, left as they were: {', '.join(missing)})")
    if bad:
        print(f"\n{len(bad)} setting(s) did not match. Fix them by hand or run again.")
    else:
        print(f"\nAll {len(target)} settings match.")
    print("Nothing has been sent to the wheel. Review the panel, then click APPLY")
    print("to write it, or LOAD FROM DEVICE to discard.")


def cmd_save(path, profiles, name):
    if name in profiles and not confirm(f'"{name}" already exists. Overwrite?'):
        sys.exit(0)
    p = open_panel()
    if confirm("Click LOAD FROM DEVICE first, so you save what is on the wheel "
               "(discards unapplied edits in the panel)?", default_yes=True):
        p.load_from_device()
    values = p.read_all()
    unknown = [k for k, v in values.items() if v is None]
    if unknown:
        raise SystemExit(f"Could not read: {', '.join(unknown)}. Nothing saved.")

    note = input("Note for this profile (optional): ").strip()
    entry = ({"_notes": note} if note else {}) | values
    profiles[name] = entry
    path.write_text(json.dumps(profiles, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f'Saved "{name}" to {path.name}:')
    print(json.dumps(entry, indent=2, ensure_ascii=False))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("name", nargs="?", help="profile to apply (omit to pick from a list)")
    ap.add_argument("--list", action="store_true", help="list profiles and exit")
    ap.add_argument("--save", metavar="NAME", help="save the panel's current values as NAME")
    ap.add_argument("--file", type=Path, default=PROFILES_FILE, help="profiles file (default: profiles.json)")
    args = ap.parse_args()

    profiles = load_profiles(args.file)
    try:
        if args.list:
            for n in profiles:
                print(n)
        elif args.save:
            cmd_save(args.file, profiles, args.save)
        else:
            cmd_apply(profiles, args.name or pick(profiles))
    except PanelError as e:
        raise SystemExit(f"Error: {e}")


if __name__ == "__main__":
    main()
