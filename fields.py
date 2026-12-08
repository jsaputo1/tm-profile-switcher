"""
The T598 settings this tool knows about, shared by panel.py, bank.py and the
window. Kept free of pywinauto so it can be imported from any thread.
"""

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


def nice_label(key):
    """ "MASTER GAIN" -> "Master gain", for display."""
    return SETTINGS[key][0].capitalize()
