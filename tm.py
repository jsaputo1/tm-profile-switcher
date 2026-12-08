"""
Thrustmaster T598 profile switcher (command line).

    python tm.py list                          # bank files
    python tm.py scan                          # which bank file is in profiles 1, 2, 3
    python tm.py compare F125-PC --slot 2      # profile 2 vs bank/F125-PC.json, per setting
    python tm.py load F125-PC --slot 3         # fill bank/F125-PC.json into profile 3
    python tm.py export GT7-PS5 --slot 1       # save profile 1 as bank/GT7-PS5.json

Leave out NAME or --slot to be asked. Open the panel on the T598 Settings page first.

Switching the panel to another profile also makes it the wheel's active profile,
so you're asked first. scan/compare/export switch back to where you started;
load stays on the profile it filled in (you click APPLY there). If the profile
on screen has unapplied edits, the panel won't switch without discarding them,
and this tool never does that: it stops and tells you.

Nothing here clicks APPLY: loading only fills in the panel. Keep the panel in
front while settings are filled in, since keystrokes go to the front window.
"""

import argparse
import sys

import bank
from bank import BankError
from panel import SETTINGS, Panel, PanelError

SLOTS = ("1", "2", "3")


# ---------------------------------------------------------------- prompts

def confirm(question, default_yes=False):
    hint = "[Y/n]" if default_yes else "[y/N]"
    answer = input(f"{question} {hint} ").strip().lower()
    return answer in ("y", "yes") or (default_yes and answer == "")


def pick_file(given):
    if given:
        return bank.check_name(given)
    names = bank.names()
    if not names:
        raise BankError(f"The bank ({bank.folder()}) is empty. Add one with: tm.py export NAME")
    for i, n in enumerate(names, 1):
        print(f"  {i:2}. {n}.json")
    choice = input("File number (Enter to cancel): ").strip()
    if not choice:
        sys.exit(0)
    if not choice.isdigit() or not 1 <= int(choice) <= len(names):
        raise BankError("Not a valid number.")
    return names[int(choice) - 1]


def pick_slot(p, given):
    """--slot if given, otherwise ask (Enter = the profile on screen)."""
    if given:
        return given
    current = p.slot()
    default = current if current in SLOTS else None
    hint = f" [Enter = {default}]" if default else ""
    answer = input(f"Which profile, 1, 2 or 3?{hint} ").strip() or default
    if answer not in SLOTS:
        raise PanelError("Profile must be 1, 2 or 3.")
    return answer


def ok_to_switch(p, slots, coming_back):
    """Ask before any switch away from the profile on screen."""
    others = [s for s in slots if s != p.slot()]
    if not others:
        return
    back = f", then back to profile {p.slot()}" if coming_back else ""
    if not confirm(f"This switches the panel to profile {', '.join(others)}{back}. "
                   f"Switching also changes the wheel's active profile. Continue?"):
        sys.exit(0)
    p.bring_to_front()


def read_slot(p, slot):
    """Read one profile's values from the wheel, switching there and back if needed."""
    if p.slot() == slot:
        return p.read_all()
    ok_to_switch(p, [slot], coming_back=True)
    print(f"Reading profile {slot}...")
    return p.read_profiles([slot])[slot]


def show(v):
    return "-" if v is None else str(v)


# ---------------------------------------------------------------- commands

def cmd_list(_args):
    print(f"Bank: {bank.folder()}")
    names = bank.names()
    for n in names:
        print(f"  {n}.json")
    if not names:
        print("  (empty)")


def cmd_scan(_args):
    p = Panel()
    ok_to_switch(p, SLOTS, coming_back=True)
    print("Reading profiles 1, 2 and 3 from the wheel (about 15 seconds)...")
    profiles = p.read_profiles(SLOTS)

    print()
    broken_all = {}
    for slot in SLOTS:
        matches, closest, broken = bank.find_matches(profiles[slot])
        broken_all |= broken
        if matches:
            label = ", ".join(f"{m}.json" for m in matches)
        elif closest:
            name, n = closest
            label = f"No match (closest: {name}.json, {n} difference{'s' if n != 1 else ''})"
        else:
            label = "No match"
        print(f"  Profile {slot} - {label}")
    for name, err in broken_all.items():
        print(f"\n  Skipped {name}.json: {err}")
    print(f"\nDone. The panel is back on profile {p.slot()}.")


def cmd_compare(args):
    name = pick_file(args.name)
    file_values, _note = bank.load(name)
    p = Panel()
    slot = pick_slot(p, args.slot)
    on_screen = p.slot() == slot
    values = read_slot(p, slot)

    rows = bank.compare_rows(values, file_values)
    print(f"\nProfile {slot} vs {name}.json\n")
    print(f"  {'setting':16} {'profile ' + slot:>11} {name + '.json':>16}")
    for key, pv, fv, status in rows:
        mark = {"same": "", "different": "<-- different", "not in file": "(not in file)"}[status]
        print(f"  {key:16} {show(pv):>11} {show(fv):>16}  {mark}")
    same = sum(r[3] == "same" for r in rows)
    diff = sum(r[3] == "different" for r in rows)
    print(f"\n  {same} same, {diff} different" +
          (f", {len(rows) - same - diff} not in the file" if same + diff < len(rows) else ""))
    if on_screen:
        print(f"  (Profile {slot} was read as the panel shows it, including any unapplied edits.)")


def cmd_load(args):
    name = pick_file(args.name)
    target, _note = bank.load(name)
    p = Panel()
    slot = pick_slot(p, args.slot)

    # Check option values against the panel before changing anything.
    bad = [f'{k}: "{v}" is not an option (options: {", ".join(p.options(k))})'
           for k, v in target.items() if SETTINGS[k][1] == "choice" and v not in p.options(k)]
    if bad:
        raise BankError(f"{name}.json has problems:\n  " + "\n  ".join(bad))

    if p.slot() != slot:
        ok_to_switch(p, [slot], coming_back=False)
        print(f"Switching to profile {slot}...")
        p.select_slot(slot)
    print(f"Filling {name}.json into profile {slot}. Keep the panel in front...")
    p.bring_to_front()
    for key in sorted(target, key=lambda k: k != "mode"):  # MODE first: it may be a preset
        p.set(key, target[key], slot)

    actual = p.read_all()
    wrong = [k for k in target if actual[k] != target[k]]
    print(f"\n  {'setting':16} {'wanted':>10} {'panel':>10}")
    for key in target:
        print(f"  {key:16} {show(target[key]):>10} {show(actual[key]):>10}  "
              f"{'ok' if key not in wrong else '<-- MISMATCH'}")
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


def cmd_export(args):
    name = bank.check_name(args.name) if args.name else bank.check_name(input("Name for the new file: "))
    if bank.path_of(name).exists() and not confirm(f"{name}.json already exists. Overwrite?"):
        sys.exit(0)
    p = Panel()
    slot = pick_slot(p, args.slot)
    if p.slot() == slot:
        # On screen: may have unapplied edits, so offer a fresh read from the wheel.
        if confirm("Click LOAD FROM DEVICE first, so you export what is on the wheel "
                   "(discards unapplied edits in the panel)?", default_yes=True):
            p.load_from_device()
    values = read_slot(p, slot)  # switching there loads it from the wheel
    unread = [k for k, v in values.items() if v is None]
    if unread:
        raise PanelError(f"Could not read: {', '.join(unread)}. Nothing saved.")
    note = input("Note for this file (optional): ").strip()
    path = bank.save(name, values, note, overwrite=True)
    print(f"Done: profile {slot} exported to {path}.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="list bank files")
    sub.add_parser("scan", help="show which bank file is in profiles 1, 2 and 3")
    for cmd, help_ in (("compare", "compare a profile with a bank file"),
                       ("load", "fill a bank file into a profile (you click APPLY)"),
                       ("export", "save a profile as a bank file")):
        sp = sub.add_parser(cmd, help=help_)
        sp.add_argument("name", nargs="?", help="bank file name (omit to be asked)")
        sp.add_argument("--slot", choices=SLOTS, help="profile 1, 2 or 3 (omit to be asked)")
    args = ap.parse_args()

    commands = {"list": cmd_list, "scan": cmd_scan, "compare": cmd_compare,
                "load": cmd_load, "export": cmd_export}
    try:
        commands[args.command](args)
    except (PanelError, BankError) as e:
        raise SystemExit(f"Error: {e}")
    except KeyboardInterrupt:
        raise SystemExit("\nCancelled.")


if __name__ == "__main__":
    main()
