"""
Dump the UI Automation tree of the running "My Thrustmaster Panel" window.

READ-ONLY: this only reads properties. It never clicks, focuses, types or
sets values, so it cannot change anything on the wheel.

Usage (panel open, wheel connected, run in a normal non-admin terminal):

    .venv\\Scripts\\python tools/inspect_panel.py            # whole tree
    .venv\\Scripts\\python tools/inspect_panel.py --depth 8  # limit depth

The tree is printed and also saved to dumps/ui_tree.txt. The panel only
exposes controls for the page currently shown, so switch to the FFB page
(and profile 3) in the panel first, then run this again for each page you
care about.

Each line looks like:
    <indent>ControlType  "Name"  id=AutomationId  class=ClassName  [extras]
where extras show the RangeValue (sliders: value/min/max/step), Value
(text boxes: current text) and Toggle (checkboxes) patterns when supported.
"""

import argparse
from pathlib import Path

from pywinauto import Desktop

WINDOW_TITLE = "My Thrustmaster Panel"
OUT_FILE = Path(__file__).resolve().parent.parent / "dumps" / "ui_tree.txt"


def pattern_info(el):
    """Return readable info about the value-like patterns an element supports.

    We go through the raw IUIAutomationElement (el.element_info.element) and
    ask for each pattern; if the control doesn't support it, the call fails
    or returns None and we skip it.
    """
    from pywinauto.uia_defines import IUIA

    raw = el.element_info.element
    ids = IUIA().UIA_dll
    extras = []

    # RangeValue: what real sliders / numeric spinners expose.
    try:
        rv = raw.GetCurrentPattern(ids.UIA_RangeValuePatternId)
        if rv:
            rv = rv.QueryInterface(ids.IUIAutomationRangeValuePattern)
            extras.append(
                f"RANGE value={rv.CurrentValue} min={rv.CurrentMinimum} "
                f"max={rv.CurrentMaximum} small={rv.CurrentSmallChange} "
                f"large={rv.CurrentLargeChange} ro={bool(rv.CurrentIsReadOnly)}"
            )
    except Exception:
        pass

    # Value: text boxes (often the number box next to a slider).
    try:
        v = raw.GetCurrentPattern(ids.UIA_ValuePatternId)
        if v:
            v = v.QueryInterface(ids.IUIAutomationValuePattern)
            extras.append(f'VALUE "{v.CurrentValue}" ro={bool(v.CurrentIsReadOnly)}')
    except Exception:
        pass

    # Toggle: checkboxes / toggle switches (0=off, 1=on, 2=indeterminate).
    try:
        t = raw.GetCurrentPattern(ids.UIA_TogglePatternId)
        if t:
            t = t.QueryInterface(ids.IUIAutomationTogglePattern)
            extras.append(f"TOGGLE state={t.CurrentToggleState}")
    except Exception:
        pass

    # Selection items: tabs, radio buttons, list items (e.g. profile 1/2/3).
    try:
        s = raw.GetCurrentPattern(ids.UIA_SelectionItemPatternId)
        if s:
            s = s.QueryInterface(ids.IUIAutomationSelectionItemPattern)
            extras.append(f"SELECTED={bool(s.CurrentIsSelected)}")
    except Exception:
        pass

    return extras


def describe(el):
    info = el.element_info
    parts = [info.control_type or "?", f'"{info.name}"']
    if info.automation_id:
        parts.append(f"id={info.automation_id}")
    if info.class_name:
        parts.append(f"class={info.class_name}")
    if not info.enabled:
        parts.append("DISABLED")
    # The panel's option buttons (profile D/1/2/3, MODE, FRICTION...) expose no
    # Selection pattern. Instead, only the currently selected option in each
    # group is keyboard-focusable (a "roving tab stop"), so we flag that.
    raw = el.element_info.element
    if info.class_name == "NamedContainerAutomationPeer" and raw.CurrentIsKeyboardFocusable:
        parts.append("*SELECTED*")
    parts += pattern_info(el)
    return "  ".join(parts)


def walk(el, depth, max_depth, lines):
    lines.append("  " * depth + describe(el))
    if depth >= max_depth:
        return
    try:
        children = el.children()
    except Exception as e:
        lines.append("  " * (depth + 1) + f"<children unavailable: {e}>")
        return
    for child in children:
        walk(child, depth + 1, max_depth, lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--depth", type=int, default=40, help="max tree depth (default 40)")
    args = ap.parse_args()

    # Find the panel's top-level window by its title (no focus change).
    windows = [w for w in Desktop(backend="uia").windows() if w.window_text() == WINDOW_TITLE]
    if not windows:
        raise SystemExit(f'No window titled "{WINDOW_TITLE}" found. Is the panel open (and not minimized)?')

    lines = []
    for w in windows:
        walk(w, 0, args.depth, lines)

    text = "\n".join(lines)
    print(text)
    OUT_FILE.parent.mkdir(exist_ok=True)
    OUT_FILE.write_text(text, encoding="utf-8")

    sliders = sum(1 for l in lines if "RANGE value=" in l)
    print(f"\n{len(lines)} elements, {sliders} with RangeValue. Saved to {OUT_FILE}")


if __name__ == "__main__":
    main()
