"""
Read and set the T598 Settings page of "My Thrustmaster Panel" (v2.0.1.0)
through UI Automation (pywinauto, UIA backend).

Reading is silent: every value comes from the UI Automation tree.

Setting uses the KEYBOARD, not the mouse. The panel exposes no "set value"
or "click" automation for its controls, but every control is keyboard-
operable, and we reach each one by focusing it through UI Automation rather
than by screen position:
  - option buttons (MODE, FRICTION, ...): focus the selected option, then
    Left/Right moves the selection.
  - sliders (MASTER GAIN, SPRING, WHEEL DAMPER): the slider has no automation
    element, but it is the tab stop right after its row's Help button. Focus
    Help, press Tab, then each Left/Right is exactly 1%.
  - ROTATION ANGLE: type the number into its text box and press Enter.
Keystrokes go to the foreground window, so before every key press we check
that the panel is still in front and still on the same profile tab, and stop
otherwise. Every value is read back afterwards.

The only mouse click left is LOAD FROM DEVICE (it has no keyboard path we
can find), and that click is checked first: we ask Windows what is under
the point and only click if it really is that button.

Nothing here clicks APPLY. Writing to the wheel is left to the user.
"""

import ctypes
import time

import win32gui
from pywinauto import Desktop, keyboard
from pywinauto.uia_defines import IUIA
from pywinauto.uia_element_info import UIAElementInfo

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

KEY_DELAY = 0.3     # pause after a single key press, for the panel to update
BURST_DELAY = 0.8   # pause after a burst of key presses


class PanelError(Exception):
    """Something the user can fix (panel closed, wrong page, lost focus...).
    The message is meant to be shown as is."""


# ---------------------------------------------------------------- small helpers

def _aid(el):
    return el.element_info.automation_id


def _rid(el):
    return tuple(el.element_info.runtime_id)


def _focusable(el):
    """The panel's option buttons have no "selected" property; instead, only
    the selected option in each group is keyboard-focusable."""
    return bool(el.element_info.element.CurrentIsKeyboardFocusable)


def _options(items):
    return [el for el in items if el.element_info.class_name == "NamedContainerAutomationPeer"]


def _focused():
    """UI Automation info for whatever has keyboard focus right now."""
    return UIAElementInfo(IUIA().get_focused_element())


# ---------------------------------------------------------------- the panel

class Panel:
    """The open Settings page. Create one per run (it looks the page up once)."""

    def __init__(self):
        self.win = next((w for w in Desktop(backend="uia").windows()
                         if w.window_text() == WINDOW_TITLE), None)
        if self.win is None:
            raise PanelError("My Thrustmaster Panel is not open (or is minimized).")
        self._scan_page()

    def _scan_page(self):
        """Find each setting's header row and controls, and the profile tabs."""
        all_els = self.win.descendants()
        scroll = next((el for el in all_els if _aid(el) == "ContentScrollViewer"), None)
        if scroll is None:
            raise PanelError("The T598 Settings page is not open in the panel.")

        # Inside each collapsible section, a setting is a "HeaderRow" group
        # followed by its controls as siblings, up to the next HeaderRow.
        self.header, self.items, self.sections = {}, {}, {}
        for drawer in scroll.descendants():
            if drawer.element_info.class_name != "CollapsibleDrawer":
                continue
            key = None
            for child in drawer.children():
                if _aid(child) == "HeaderRow":
                    key = LABEL_TO_KEY.get(child.element_info.name)
                    if key:
                        self.header[key], self.items[key], self.sections[key] = child, [], drawer
                elif key and _aid(child) != "HeaderButton":
                    self.items[key].append(child)
        missing = [k for k in SETTINGS if k not in self.items]
        if missing:
            raise PanelError("These settings were not found on the page (panel updated?): "
                             + ", ".join(missing))

        # Profile tabs D/1/2/3 (only the profile tabs use these exact names
        # outside the settings sections).
        self.tabs = {}
        for el in all_els:
            name = el.element_info.name
            if (name in PROFILE_SLOTS and el.element_info.class_name == "NamedContainerAutomationPeer"
                    and name not in self.tabs):
                self.tabs[name] = el

        self.load_button = next((el for el in all_els if el.element_info.control_type == "Text"
                                 and el.element_info.name == "LOAD FROM DEVICE"), None)

    # ------------------------------------------------------------ reading

    def slot(self):
        """Which profile tab (D/1/2/3) is selected, or None."""
        return next((name for name, el in self.tabs.items() if _focusable(el)), None)

    def read(self, key):
        items, kind = self.items[key], SETTINGS[key][1]
        if kind == "slider":
            return int(next(el for el in items if _aid(el) == "ThumbValue").element_info.name.rstrip("%"))
        if kind == "angle":
            box = next(el for el in items if _aid(el) == "ValueEntryInput")
            return int(box.iface_value.CurrentValue.rstrip("°"))
        chosen = [el for el in _options(items) if _focusable(el)]
        return chosen[0].element_info.name.upper() if len(chosen) == 1 else None

    def read_all(self):
        return {key: self.read(key) for key in SETTINGS}

    def options(self, key):
        """Valid values for a choice setting, as the panel shows them."""
        return [el.element_info.name.upper() for el in _options(self.items[key])]

    # ------------------------------------------------------------ keyboard

    def bring_to_front(self):
        self.win.set_focus()
        time.sleep(0.3)

    def _check(self, slot):
        """Guard run before every key press."""
        if win32gui.GetForegroundWindow() != self.win.handle:
            raise PanelError("Another window came to the front, so I stopped. "
                             "Keep the panel in front while settings are filled in.")
        if self.slot() != slot:
            raise PanelError(f"The selected profile changed (expected {slot}), so I stopped.")

    def _keys(self, slot, keys, delay=KEY_DELAY):
        self._check(slot)
        keyboard.send_keys(keys)
        time.sleep(delay)

    def _focus(self, el, expect, slot):
        """Give keyboard focus to `el` via UI Automation, and check it took.
        `expect(info)` decides whether the focused element is the right one.
        Checks first that the panel is still in front: focusing a control would
        silently pull the panel back, hiding that something else took over."""
        self._check(slot)
        self._expand(el)
        el.set_focus()
        time.sleep(KEY_DELAY)
        if not expect(_focused()):
            raise PanelError("Could not put keyboard focus on a control. Is the panel in front?")

    def _expand(self, el):
        """Open the element's section if it is collapsed (no mouse needed)."""
        for key, items in self.items.items():
            if el is self.header[key] or any(_rid(el) == _rid(i) for i in items):
                drawer = self.sections[key]
                try:
                    if drawer.get_expand_state() == 0:  # 0 = collapsed
                        drawer.expand()
                        time.sleep(0.4)
                except Exception:
                    pass
                return

    def set(self, key, value, slot):
        """Set one setting on the current page. `slot` is the profile tab we
        expect to stay on. Returns the value read back afterwards."""
        kind = SETTINGS[key][1]
        if self.read(key) == value:
            return value
        if kind == "choice":
            self._set_choice(key, value, slot)
        elif kind == "slider":
            self._set_slider(key, value, slot)
        else:
            self._set_angle(value, slot)
        return self.read(key)

    def _set_choice(self, key, value, slot):
        opts = _options(self.items[key])
        names = [el.element_info.name.upper() for el in opts]
        if value not in names:
            raise PanelError(f'"{value}" is not an option for {key}. Options: {", ".join(names)}')
        ids = {_rid(el) for el in opts}
        current = next(el for el in opts if _focusable(el))
        self._focus(current, lambda f: tuple(f.runtime_id) in ids, slot)

        # Each Left/Right moves the selection one option.
        for _attempt in range(2):
            now = self.read(key)
            if now == value:
                return
            steps = names.index(value) - names.index(now)
            if tuple(_focused().runtime_id) not in ids:
                raise PanelError(f"Keyboard focus left {key} unexpectedly, so I stopped.")
            arrow = "{RIGHT}" if steps > 0 else "{LEFT}"
            self._keys(slot, arrow * abs(steps), BURST_DELAY if abs(steps) > 1 else KEY_DELAY)

    def _set_slider(self, key, value, slot):
        # The slider is the next tab stop after its Help button. It has no
        # automation element, so focus shows up as the window's input pane.
        help_btn = next(c for c in self.header[key].children() if _aid(c) == "HelpIcon")
        self._focus(help_btn, lambda f: f.automation_id == "HelpIcon", slot)
        self._keys(slot, "{TAB}")
        if _focused().class_name != "InputSiteWindowClass":
            raise PanelError(f"Could not reach the {key} slider with the keyboard (panel layout changed?).")

        # Confirm it IS this slider: one step towards the target must change it.
        before = self.read(key)
        toward = 1 if value > before else -1
        self._keys(slot, "{RIGHT}" if toward > 0 else "{LEFT}")
        if self.read(key) != before + toward:
            raise PanelError(f"Arrow keys did not move the {key} slider, so I stopped.")

        # Then send the rest in one burst (1% per key), and correct if needed.
        for _attempt in range(3):
            diff = value - self.read(key)
            if diff == 0:
                return
            if _focused().class_name != "InputSiteWindowClass":
                raise PanelError(f"Keyboard focus left the {key} slider unexpectedly, so I stopped.")
            arrow = "{RIGHT}" if diff > 0 else "{LEFT}"
            self._keys(slot, arrow * abs(diff), BURST_DELAY if abs(diff) > 1 else KEY_DELAY)

    def _set_angle(self, value, slot):
        box = next(el for el in self.items["rotation_angle"] if _aid(el) == "ValueEntryInput")
        self._focus(box, lambda f: f.automation_id == "ValueEntryInput", slot)
        # Select all, type the number, Enter to commit. (Setting the text
        # through UI Automation is ignored by the panel, so we type it.)
        self._keys(slot, "^a")
        self._keys(slot, str(value))
        self._keys(slot, "{ENTER}", BURST_DELAY)

    # ------------------------------------------------------------ profile tabs

    def _popups(self):
        """The panel's in-window dialogs (e.g. "UNSAVED CHANGES")."""
        return [el for el in self.win.descendants(control_type="Window")
                if el.element_info.class_name == "Popup"]

    def _cancel_popups(self):
        """Close dialogs with their Close (X) button, which cancels them. This
        is a real button, so it's pressed through UI Automation (no mouse)."""
        for pop in reversed(self._popups()):
            btn = next((b for b in pop.descendants(control_type="Button")
                        if _aid(b) == "CloseButton"), None)
            if btn is not None:
                btn.invoke()
                time.sleep(0.8)

    def select_slot(self, target):
        """Switch the panel to profile tab 1, 2 or 3. NOTE: this also makes it
        the wheel's active profile. Switching loads that profile from the wheel.

        If the current profile has unapplied edits, the panel asks before
        discarding them. We never discard them: we cancel and report instead.
        """
        if target not in ("1", "2", "3"):
            raise PanelError(f"Profile must be 1, 2 or 3, not {target!r}.")
        order = list(PROFILE_SLOTS)
        while (current := self.slot()) != target:
            tab = self.tabs[current]
            self._focus(tab, lambda f: tuple(f.runtime_id) == _rid(tab), current)
            # Left/Right on the tabs moves one profile at a time.
            arrow = "{RIGHT}" if order.index(target) > order.index(current) else "{LEFT}"
            self._keys(current, arrow, 1.0)
            if self._popups():
                self._cancel_popups()
                raise PanelError(
                    f"Profile {current} has unapplied edits in the panel, and switching would "
                    f"discard them. Click APPLY to keep them or LOAD FROM DEVICE to drop them, "
                    f"then try again.")
            if self.slot() == current:
                raise PanelError(f"Could not switch from profile {current} (the tab did not change).")
            self._settle()

    def read_profiles(self, slots=("1", "2", "3")):
        """Read several profiles by switching to each, then switch back to the
        profile that was selected at the start (also on error).

        NOTE: switching changes the wheel's active profile while this runs.
        If the profile on screen has unapplied edits this stops before
        switching (see select_slot), so edits are never discarded.
        Returns {slot: values}.
        """
        start = self.slot()
        result = {}
        # Read the one on screen first, then the rest in tab order.
        order = sorted(slots, key=lambda s: (s != start, s))
        try:
            for s in order:
                self.select_slot(s)
                result[s] = self.read_all()
        finally:
            if start in ("1", "2", "3") and self.slot() != start and not self._popups():
                self.select_slot(start)
        return result

    def _settle(self, timeout=8):
        """After a profile switch the page reloads from the wheel: re-find the
        controls and wait until two reads in a row agree."""
        time.sleep(1.5)
        end, last = time.time() + timeout, None
        while time.time() < end:
            self._scan_page()
            now = self.read_all()
            if now == last:
                return
            last = now
            time.sleep(0.5)
        raise PanelError("The panel did not finish loading the profile.")

    # ------------------------------------------------------------ LOAD FROM DEVICE

    def load_from_device(self):
        """Click LOAD FROM DEVICE: the panel re-reads the selected profile from
        the wheel, discarding unapplied edits. Reads only; writes nothing."""
        if self.load_button is None:
            raise PanelError("LOAD FROM DEVICE button not found.")
        self.bring_to_front()
        r = self.load_button.rectangle()
        x, y = (r.left + r.right) // 2, (r.top + r.bottom) // 2
        # Only click if Windows agrees that the button text is what's there.
        from comtypes.gen.UIAutomationClient import tagPOINT
        hit = UIAElementInfo(IUIA().iuia.ElementFromPoint(tagPOINT(x, y)))
        if hit.name != "LOAD FROM DEVICE":
            raise PanelError("LOAD FROM DEVICE is covered or off screen, so I did not click it.")
        _click(x, y)
        time.sleep(3)  # the panel talks to the wheel


# ---------------------------------------------------------------- mouse click
# SendInput, scaled to the whole virtual desktop so it works on any monitor
# (including ones left of / above the primary, where coordinates are negative).

class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long), ("mouseData", ctypes.c_ulong),
                ("dwFlags", ctypes.c_ulong), ("time", ctypes.c_ulong), ("dwExtraInfo", ctypes.c_size_t)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", ctypes.c_ulong), ("mi", _MOUSEINPUT)]


def _mouse(x, y, flags):
    m = ctypes.windll.user32.GetSystemMetrics
    vx, vy, vw, vh = m(76), m(77), m(78), m(79)  # virtual desktop rectangle
    nx, ny = (x - vx) * 65535 // (vw - 1), (y - vy) * 65535 // (vh - 1)
    flags |= 0x0001 | 0x8000 | 0x4000  # MOVE | ABSOLUTE | VIRTUALDESK
    inp = _INPUT(0, _MOUSEINPUT(nx, ny, 0, flags, 0, 0))
    ctypes.windll.user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(inp))


def _click(x, y):
    _mouse(x, y, 0)
    time.sleep(0.05)
    _mouse(x, y, 0x0002)  # LEFTDOWN
    time.sleep(0.05)
    _mouse(x, y, 0x0004)  # LEFTUP


if __name__ == "__main__":
    # Read-only check: print what the panel currently shows.
    import json
    try:
        p = Panel()
        print("profile selected:", p.slot())
        print(json.dumps(p.read_all(), indent=2))
    except PanelError as e:
        print("Error:", e)
