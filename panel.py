"""
Read and drive the settings page of "My Thrustmaster Panel" (v2.0.1.0) via
UI Automation (pywinauto, UIA backend).

How the page is exposed (see README for details):
  - Each setting is a "HeaderRow" group (e.g. "MASTER GAIN") followed by its
    controls as siblings inside a collapsible section ("CollapsibleDrawer").
  - Sliders have no RangeValue pattern: only a "ThumbValue" text ("90%"), a
    "Thumb" image and Min/Max labels. We read the text and set them by
    dragging the thumb with the real mouse.
  - Option buttons have no Invoke/Selection pattern. The selected option in a
    group is the only one that is keyboard-focusable; we set them by clicking.
  - ROTATION ANGLE has a real text box ("ValueEntryInput").

Nothing here clicks APPLY. Writing to the wheel is always left to the user.
"""

import ctypes
import time

from pywinauto import Desktop

WINDOW_TITLE = "My Thrustmaster Panel"

# Our setting keys -> (label shown in the panel, kind).
#   slider: int 0-100 (percent)
#   angle:  int degrees, 140-1080
#   choice: string, exactly as the option is labelled in the panel (upper case)
SETTINGS = {
    "master_gain":    ("MASTER GAIN",    "slider"),
    "mode":           ("MODE",           "choice"),  # BEGINNER / SPORT / PERFORMANCE / EXTREME
    "spring":         ("SPRING",         "slider"),
    "wheel_damper":   ("WHEEL DAMPER",   "slider"),
    "rotation_angle": ("ROTATION ANGLE", "angle"),
    "truck_mode":     ("TRUCK MODE",     "choice"),  # NONE / NORMAL / INVERTED
    "end_stop":       ("END STOP",       "choice"),  # LOW / MID / HIGH
    "game_damper":    ("GAME DAMPER",    "choice"),  # LOW / MID / HIGH / EXT
    "boost_low":      ("BOOST LOW",      "choice"),  # -2 / -1 / 0 / +1 / +2
    "boost_high":     ("BOOST HIGH",     "choice"),  # -2 / -1 / 0 / +1 / +2
    "friction":       ("FRICTION",       "choice"),  # OFF / LOW / MID / HIGH
    "speed":          ("SPEED",          "choice"),  # LOW / MID / HIGH / EXT
    "inertia":        ("INERTIA",        "choice"),  # OFF / MID / HIGH / EXT
    "gear_jolt":      ("GEAR JOLT",      "choice"),  # OFF / LOW / MID / HIGH
    "engine_roar":    ("ENGINE ROAR",    "choice"),  # OFF / LOW / MID / HIGH
}
LABEL_TO_KEY = {label: key for key, (label, _kind) in SETTINGS.items()}
PROFILE_SLOTS = ("D", "1", "2", "3")


# ---------------------------------------------------------------- finding

def find_window():
    for w in Desktop(backend="uia").windows():
        if w.window_text() == WINDOW_TITLE:
            return w
    raise SystemExit(f'"{WINDOW_TITLE}" is not open (or is minimized).')


def _aid(el):
    return el.element_info.automation_id


def _focusable(el):
    """True for the selected option in a group (see module docstring)."""
    return bool(el.element_info.element.CurrentIsKeyboardFocusable)


def _option_groups(items):
    return [el for el in items if el.element_info.class_name == "NamedContainerAutomationPeer"]


def setting_rows(win):
    """Return {key: [elements after its HeaderRow]} for every known setting.

    Fails loudly if the settings page isn't open.
    """
    scroll = next((el for el in win.descendants() if _aid(el) == "ContentScrollViewer"), None)
    if scroll is None:
        raise SystemExit("The T598 Settings page is not open in the panel.")

    rows = {}
    for drawer in scroll.descendants():
        if drawer.element_info.class_name != "CollapsibleDrawer":
            continue
        current = None
        for child in drawer.children():
            if _aid(child) == "HeaderRow":
                current = LABEL_TO_KEY.get(child.element_info.name)
                if current is None:
                    print(f'  note: unknown setting "{child.element_info.name}" ignored')
                else:
                    rows[current] = []
            elif current is not None and _aid(child) != "HeaderButton":
                rows[current].append(child)
    return rows


def selected_slot(win):
    """Which profile tab (D/1/2/3) is selected, or None."""
    for el in win.descendants(class_name="NamedContainerAutomationPeer"):
        if el.element_info.name in PROFILE_SLOTS and _focusable(el):
            return el.element_info.name
    return None


def find_text(win, text):
    """A text element (e.g. the label of the APPLY button) by its exact text."""
    for el in win.descendants(control_type="Text"):
        if el.element_info.name == text:
            return el
    raise LookupError(f'No "{text}" text in the panel')


# ---------------------------------------------------------------- reading

def read_value(key, items):
    kind = SETTINGS[key][1]
    if kind == "slider":
        txt = next(el for el in items if _aid(el) == "ThumbValue").element_info.name
        return int(txt.rstrip("%"))
    if kind == "angle":
        box = next(el for el in items if _aid(el) == "ValueEntryInput")
        return int(box.iface_value.CurrentValue.rstrip("°"))
    # choice: the one focusable option; use its on-screen (upper-case) label
    chosen = [el for el in _option_groups(items) if _focusable(el)]
    if len(chosen) != 1:
        return None  # couldn't tell
    return chosen[0].element_info.name.upper()


def read_settings(win=None):
    win = win or find_window()
    rows = setting_rows(win)
    return {key: read_value(key, rows[key]) for key in SETTINGS if key in rows}


# ---------------------------------------------------------------- input
# These move the real mouse, so the panel must be visible and on top.

def bring_to_front(win):
    win.set_focus()
    time.sleep(0.3)


def click(el):
    """Scroll an element into view and click its centre."""
    try:
        el.iface_scroll_item.ScrollIntoView()
        time.sleep(0.2)
    except Exception:
        pass
    el.click_input()


# Mouse input via the Win32 SendInput call. pywinauto's mouse.move() scales
# its coordinates to the primary monitor only, so drags fail on a monitor to
# the left of (or above) it, where coordinates are negative. Scaling to the
# whole virtual desktop (MOUSEEVENTF_VIRTUALDESK) works on every monitor.

class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long), ("mouseData", ctypes.c_ulong),
                ("dwFlags", ctypes.c_ulong), ("time", ctypes.c_ulong), ("dwExtraInfo", ctypes.c_size_t)]


class _INPUT(ctypes.Structure):
    # INPUT is a union of mouse/keyboard/hardware input; the mouse member is
    # the largest, so this layout matches the real struct size.
    _fields_ = [("type", ctypes.c_ulong), ("mi", _MOUSEINPUT)]


_MOVE, _LEFTDOWN, _LEFTUP = 0x0001, 0x0002, 0x0004
_ABSOLUTE, _VIRTUALDESK = 0x8000, 0x4000


def _mouse(x, y, flags):
    """Send one mouse event at screen pixel (x, y)."""
    m = ctypes.windll.user32.GetSystemMetrics
    vx, vy, vw, vh = m(76), m(77), m(78), m(79)  # virtual desktop rect
    nx = (x - vx) * 65535 // (vw - 1)  # SendInput wants 0..65535
    ny = (y - vy) * 65535 // (vh - 1)
    inp = _INPUT(0, _MOUSEINPUT(nx, ny, 0, flags | _MOVE | _ABSOLUTE | _VIRTUALDESK, 0, 0))
    ctypes.windll.user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(inp))


def _drag(x0, y, x1):
    """Press at (x0, y), move to (x1, y) in small steps, release."""
    _mouse(x0, y, 0)
    time.sleep(0.05)
    _mouse(x0, y, _LEFTDOWN)
    time.sleep(0.05)
    steps = max(5, abs(x1 - x0) // 4)
    for i in range(1, steps + 1):
        _mouse(x0 + (x1 - x0) * i // steps, y, 0)
        time.sleep(0.01)
    _mouse(x1, y, _LEFTUP)
    time.sleep(0.3)


def set_slider(key, items, target, max_tries=6):
    """Drag a slider's thumb until its value reads `target`. Returns final value."""
    thumb = next(el for el in items if _aid(el) == "Thumb")
    lo = next(el for el in items if _aid(el) == "MinLabel").rectangle()
    hi = next(el for el in items if _aid(el) == "MaxLabel").rectangle()
    # First guess at pixels per percent; refined from what each drag achieves.
    px_per = (hi.right - lo.left) * 0.9 / 100

    current = read_value(key, items)
    for _ in range(max_tries):
        if current == target:
            break
        r = thumb.rectangle()
        x, y = (r.left + r.right) // 2, (r.top + r.bottom) // 2
        dx = round((target - current) * px_per) or (1 if target > current else -1)
        _drag(x, y, x + dx)
        new = read_value(key, items)
        if abs(new - current) >= 3:  # big enough move to learn the scale from
            px_per = abs(dx / (new - current))
        current = new
    return current


if __name__ == "__main__":
    # Quick read-only check: print what the panel currently shows.
    import json
    w = find_window()
    print("profile slot selected:", selected_slot(w))
    print(json.dumps(read_settings(w), indent=2))
