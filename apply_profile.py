"""
Fill a saved FFB profile into profile 3 of My Thrustmaster Panel, or save
what the panel shows as a new profile.

    python apply_profile.py                 # pick a profile from a list
    python apply_profile.py "F125-PC"       # apply one by name
    python apply_profile.py --list          # just list profiles
    python apply_profile.py --save NAME     # save the panel's current values

Before running: open the panel, go to T598 Settings, select profile 3.

This script never clicks APPLY. It fills in the controls and checks them; you
review and click APPLY yourself (that is what writes to the wheel). To throw
away what it filled in, click LOAD FROM DEVICE.

While it runs it moves your real mouse; don't touch it until it's done.
"""

import argparse
import json
import sys
import time
from pathlib import Path

import panel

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
        if key not in panel.SETTINGS:
            errors.append(f"unknown setting '{key}' (known: {', '.join(panel.SETTINGS)})")
            continue
        kind = panel.SETTINGS[key][1]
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


# ---------------------------------------------------------------- panel checks

def open_settings_page():
    """Find the panel and make sure profile 3 is the one on screen."""
    win = panel.find_window()
    rows = panel.setting_rows(win)  # exits if the Settings page isn't open
    slot = panel.selected_slot(win)
    if slot != TARGET_SLOT:
        # We don't switch tabs ourselves: it's not known whether selecting a
        # tab changes the wheel's active profile.
        raise SystemExit(f"Profile {slot} is selected in the panel. Select profile {TARGET_SLOT} and run again.")
    return win, rows


# ---------------------------------------------------------------- applying

def make_visible(items):
    """Expand the setting's section if collapsed, then scroll it into view."""
    drawer = items[0].parent()
    try:
        if drawer.get_expand_state() == 0:  # 0 = collapsed
            drawer.expand()
            time.sleep(0.4)
    except Exception:
        pass  # no ExpandCollapse pattern: nothing to expand
    try:
        items[0].iface_scroll_item.ScrollIntoView()
        time.sleep(0.3)
    except Exception:
        pass


def set_choice(key, items, value):
    options = panel._option_groups(items)
    match = [el for el in options if el.element_info.name.upper() == value.upper()]
    if not match:
        valid = ", ".join(el.element_info.name.upper() for el in options)
        raise ValueError(f'"{value}" is not an option for {key} (options: {valid})')
    panel.click(match[0])
    time.sleep(0.3)


def set_angle(items, value):
    box = next(el for el in items if panel._aid(el) == "ValueEntryInput")
    panel.click(box)
    # Select everything in the box, type the number, Enter to commit.
    box.type_keys("^a{BACKSPACE}" + str(value) + "{ENTER}", pause=0.03)
    time.sleep(0.5)


def apply(win, rows, target):
    # MODE first: it may be a preset that changes other settings.
    order = sorted(target, key=lambda k: k != "mode")
    panel.bring_to_front(win)
    for key in order:
        if key not in rows:
            print(f"  {key}: not found on the page, skipped")
            continue
        items = rows[key]
        want = target[key]
        if panel.read_value(key, items) == want:
            continue
        make_visible(items)
        kind = panel.SETTINGS[key][1]
        try:
            if kind == "slider":
                panel.set_slider(key, items, want)
            elif kind == "angle":
                set_angle(items, want)
            else:
                set_choice(key, items, want)
        except Exception as e:
            print(f"  {key}: could not set ({e})")


def report(win, target):
    """Read everything back and show target vs what the panel now shows."""
    actual = panel.read_settings(win)
    bad = 0
    print(f"\n  {'setting':16} {'wanted':>10} {'panel':>10}")
    for key in target:
        ok = actual.get(key) == target[key]
        bad += not ok
        print(f"  {key:16} {target[key]!s:>10} {actual.get(key)!s:>10}  {'ok' if ok else '<-- MISMATCH'}")
    return bad


# ---------------------------------------------------------------- commands

def cmd_apply(path, profiles, name):
    if name not in profiles:
        raise SystemExit(f'No profile "{name}". Have: {", ".join(profiles)}')
    validate(name, profiles[name])
    target = settings_of(profiles[name])
    win, rows = open_settings_page()

    print(f'\nFilling "{name}" into panel profile {TARGET_SLOT}. Hands off the mouse...')
    apply(win, rows, target)
    bad = report(win, target)

    missing = [k for k in panel.SETTINGS if k not in target]
    if missing:
        print(f"\n  (not in this profile, left as they were: {', '.join(missing)})")
    if bad:
        print(f"\n{bad} setting(s) did not match. Fix them by hand or run again.")
    print("\nNothing has been sent to the wheel. Review the panel, then click APPLY")
    print("to write it, or LOAD FROM DEVICE to discard.")


def cmd_save(path, profiles, name):
    if name in profiles and not confirm(f'"{name}" already exists. Overwrite?'):
        sys.exit(0)
    win, _rows = open_settings_page()
    if confirm("Click LOAD FROM DEVICE first, so you save what is on the wheel "
               "(discards unapplied edits in the panel)?", default_yes=True):
        panel.bring_to_front(win)
        panel.click(panel.find_text(win, "LOAD FROM DEVICE"))
        time.sleep(3)
    values = panel.read_settings(win)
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
    if args.list:
        for n in profiles:
            print(n)
    elif args.save:
        cmd_save(args.file, profiles, args.save)
    else:
        cmd_apply(args.file, profiles, args.name or pick(profiles))


if __name__ == "__main__":
    main()
