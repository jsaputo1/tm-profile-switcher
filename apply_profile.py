"""
Fill a bank profile into profile 1, 2 or 3 of My Thrustmaster Panel, or save
a panel profile into the bank.

    python apply_profile.py                          # pick a file, then a profile
    python apply_profile.py F125-PC --slot 3         # load bank/F125-PC.json into profile 3
    python apply_profile.py --save GT7-PS5 --slot 1  # save profile 1 as bank/GT7-PS5.json
    python apply_profile.py --list                   # list bank files

Before running: open the panel and go to the T598 Settings page.

Switching the panel to another profile also makes it the wheel's active
profile, so the script asks first. If the profile on screen has unapplied
edits, the panel won't switch without discarding them; the script never
does that. It stops and tells you instead.

This script never clicks APPLY. It fills in the controls by keyboard and
checks them; you review and click APPLY yourself (that is what writes to the
wheel). Keep the panel in front while it runs: keystrokes go to the front window.
"""

import argparse
import sys

import bank
from bank import BankError
from panel import SETTINGS, Panel, PanelError


def confirm(question, default_yes=False):
    hint = "[Y/n]" if default_yes else "[y/N]"
    answer = input(f"{question} {hint} ").strip().lower()
    return answer in ("y", "yes") or (default_yes and answer == "")


def pick_file():
    names = bank.names()
    if not names:
        raise BankError("The bank is empty. Save a profile with --save NAME.")
    for i, n in enumerate(names, 1):
        print(f"  {i:2}. {n}.json")
    choice = input("File number (Enter to cancel): ").strip()
    if not choice:
        sys.exit(0)
    if not choice.isdigit() or not 1 <= int(choice) <= len(names):
        raise BankError("Not a valid number.")
    return names[int(choice) - 1]


def pick_slot(p, given):
    """Use --slot if given, otherwise ask (Enter = the profile on screen)."""
    current = p.slot()
    if given:
        return given
    default = current if current in ("1", "2", "3") else None
    hint = f" [Enter = {default}]" if default else ""
    answer = input(f"Which panel profile, 1, 2 or 3?{hint} ").strip() or default
    if answer not in ("1", "2", "3"):
        raise PanelError("Profile must be 1, 2 or 3.")
    return answer


def go_to_slot(p, slot):
    """Switch the panel to `slot` if needed, after asking."""
    if p.slot() == slot:
        return
    if not confirm(f"The panel is on profile {p.slot()}. Switch to profile {slot}? "
                   f"(This also makes it the wheel's active profile.)"):
        sys.exit(0)
    print(f"Switching to profile {slot}...")
    p.bring_to_front()
    p.select_slot(slot)


# ---------------------------------------------------------------- commands

def cmd_apply(name, slot_arg):
    target, note = bank.load(name)
    p = Panel()
    slot = pick_slot(p, slot_arg)

    # Check option values against the panel before changing anything.
    bad = [f'{k}: "{v}" is not an option (options: {", ".join(p.options(k))})'
           for k, v in target.items() if SETTINGS[k][1] == "choice" and v not in p.options(k)]
    if bad:
        raise BankError(f"{name}.json has problems:\n  " + "\n  ".join(bad))

    go_to_slot(p, slot)
    print(f'\nFilling {name}.json into profile {slot}. Keep the panel in front...')
    p.bring_to_front()
    # MODE first: it may be a preset that changes other settings.
    for key in sorted(target, key=lambda k: k != "mode"):
        p.set(key, target[key], slot)

    actual = p.read_all()
    wrong = [k for k in target if actual[k] != target[k]]
    print(f"\n  {'setting':16} {'wanted':>10} {'panel':>10}")
    for key in target:
        mark = "ok" if key not in wrong else "<-- MISMATCH"
        print(f"  {key:16} {target[key]!s:>10} {actual[key]!s:>10}  {mark}")
    left_out = [k for k in SETTINGS if k not in target]
    if left_out:
        print(f"\n  (not in this file, left as they were: {', '.join(left_out)})")

    if wrong:
        print(f"\nProblem: {len(wrong)} setting(s) did not take. Fix them by hand or run again.")
        print("Nothing has been sent to the wheel.")
    else:
        print(f"\nDone: all {len(target)} settings from {name}.json are filled into profile {slot}.")
        print("Nothing has been sent to the wheel yet. Review the panel, then click APPLY to")
        print("write it, or LOAD FROM DEVICE to discard.")


def cmd_save(name, slot_arg):
    name = bank.check_name(name)
    if bank.path_of(name).exists() and not confirm(f"{name}.json already exists. Overwrite?"):
        sys.exit(0)
    p = Panel()
    slot = pick_slot(p, slot_arg)
    if p.slot() == slot:
        # Already on screen: may have unapplied edits, so offer a fresh read.
        if confirm("Click LOAD FROM DEVICE first, so you save what is on the wheel "
                   "(discards unapplied edits in the panel)?", default_yes=True):
            p.load_from_device()
    else:
        go_to_slot(p, slot)  # switching loads the profile from the wheel

    values = p.read_all()
    unread = [k for k, v in values.items() if v is None]
    if unread:
        raise PanelError(f"Could not read: {', '.join(unread)}. Nothing saved.")
    note = input("Note for this profile (optional): ").strip()
    path = bank.save(name, values, note, overwrite=True)
    print(f"Done: profile {slot} saved as {path.relative_to(bank.BANK_DIR.parent)}.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("name", nargs="?", help="bank file to load (omit to pick from a list)")
    ap.add_argument("--slot", choices=("1", "2", "3"), help="panel profile to use (omit to be asked)")
    ap.add_argument("--save", metavar="NAME", help="save a panel profile as bank/NAME.json")
    ap.add_argument("--list", action="store_true", help="list bank files and exit")
    args = ap.parse_args()

    try:
        if args.list:
            for n in bank.names():
                print(f"{n}.json")
        elif args.save:
            cmd_save(args.save, args.slot)
        else:
            cmd_apply(args.name or pick_file(), args.slot)
    except (PanelError, BankError) as e:
        raise SystemExit(f"Error: {e}")
    except KeyboardInterrupt:
        raise SystemExit("\nCancelled.")


if __name__ == "__main__":
    main()
