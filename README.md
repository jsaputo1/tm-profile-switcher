# tm-profile-switcher

Keep any number of Thrustmaster T598 force feedback setups (per game or car) in a
JSON file. Load one into **profile 3** of *My Thrustmaster Panel* using UI automation.
The script fills in the controls and stops there: you click APPLY yourself.

Changes in the panel only reach the wheel when **APPLY** is clicked. **LOAD FROM DEVICE**
discards unapplied edits and shows what the wheel actually holds.

## Setup

Run this in a normal (non-admin) terminal, the same privilege level as the panel:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

## Usage

Open the panel, go to **T598 Settings** and select **profile 3**. The script refuses to
run on any other profile, and it never switches tabs itself.

```powershell
.venv\Scripts\python apply_profile.py               # pick from a numbered list
.venv\Scripts\python apply_profile.py "F125-PC"     # apply by name
.venv\Scripts\python apply_profile.py --save NAME   # save what the panel shows
.venv\Scripts\python apply_profile.py --list
```

Applying sets each control, reads everything back and prints a wanted/panel table.
Then click **APPLY** in the panel to write to the wheel, or **LOAD FROM DEVICE** to discard.
Settings are typed in with the keyboard. Keep the panel in front while it runs: if another
window comes to the front, the script stops and says so.

`--save` offers to click LOAD FROM DEVICE first, so you save what is on the wheel
rather than unapplied edits.

## profiles.json

One entry per profile. Keys starting with `_` (such as `_notes`) are ignored. A profile
may leave settings out; those stay as they are in the panel.

```jsonc
"F125-PC": {
  "_notes": "F1 25 (PC)",
  "master_gain": 90, "spring": 0, "wheel_damper": 0,   // 0-100
  "rotation_angle": 900,                                // 140-1080
  "mode": "EXTREME", "friction": "OFF", "boost_low": "0" // option text as shown in the panel
}
```

The full list of keys, with each key's panel label and allowed options, is `SETTINGS` in
[panel.py](panel.py). The script checks option values against the buttons the panel
actually shows.

## Tools (read-only)

| Script | What it does |
| --- | --- |
| `tools/inspect_panel.py` | Prints the panel's UI Automation tree (control names, ids, slider values and ranges) and saves it to `dumps/ui_tree.txt`. It only shows the page currently open in the panel. |
| `tools/snapshot_files.py before` / `after` | Hashes the panel's package folder, `C:\Program Files\Guillemot` and `HKCU\Software\Thrustmaster`, then diffs the two snapshots. It checks whether a setting change gets written to disk. |

Neither tool clicks, types or sets anything in the panel.

## Findings so far

- The panel is a WinUI 3 app (v2.0.1.0). Its controls have AutomationIds such as
  `SettingsButton` and `DeviceNameText`, which makes UI Automation a good fit.
- Its data folder (`%LOCALAPPDATA%\Packages\GuillemotCorporationS.A.MyThrustmasterPanel_8xwe70zhjb9zg\LocalState`)
  holds only firmware images, an updater, and a `.config` file with account and cloud fields
  (`TuningProfile`, `UserTunings: null`). There are no FFB values in it.
- `HKCU\Software\Thrustmaster` holds only two unrelated values (`apiBridge\maintenance`, `TMSDK\connexion`).
- **Before/after test:** changing MASTER GAIN on profile 3 from 100 to 90% and clicking Apply
  changed no watched file or registry value. Profiles live on the wheelbase.

### How the settings page is exposed (panel 2.0.1.0)

Profile tabs `D 1 2 3`, then five collapsible sections:

| Section | Setting | Control |
| --- | --- | --- |
| Force Adjustment | MASTER GAIN, SPRING, WHEEL DAMPER | custom slider, 0–100 % |
| | MODE | Beginner / Sport / Performance / Extreme |
| Wheel | ROTATION ANGLE | presets Custom / 270°…1080°, plus a text box (140–1080) |
| | TRUCK MODE | None / Normal / Inverted |
| | END STOP | LOW / MID / HIGH |
| Game Enhancement | GAME DAMPER | Low / Mid / High / Ext |
| | BOOST LOW, BOOST HIGH | -2 / -1 / 0 / +1 / +2 |
| Steering Dynamics | FRICTION | OFF / LOW / MID / HIGH |
| | SPEED | Low / Mid / High / Ext |
| | INERTIA | Off / Mid / High / Ext |
| Extra Effects | GEAR JOLT, ENGINE ROAR | Off / Low / Mid / High |

Buttons at the bottom: SET FACTORY SETTINGS, LOAD FROM DEVICE, APPLY.

What UI Automation gives us:

- **Reading works for everything.** Slider values appear as text (`ThumbValue` = "90%").
  The selected option in each group is the only one marked keyboard-focusable.
- **Nothing can be set through UIA directly.** The sliders have no RangeValue pattern, and
  the option buttons have no Invoke or SelectionItem pattern. Setting the rotation angle
  box's Value through UIA is ignored by the panel.
- **Everything can be set from the keyboard**, so `panel.py` does not use the mouse to set
  values. Each control is focused through UIA, not by screen position:

  | Control | How it is set |
  | --- | --- |
  | Option buttons | Focus the selected option; Left/Right moves the selection one option |
  | Sliders | Focus the row's Help button, then Tab (the slider has no UIA element of its own). Each Left/Right is exactly 1%; Home, End, PgUp/PgDn do nothing. |
  | Rotation angle | Focus the text box, Ctrl+A, type the number, Enter. The panel clamps to 140–1080. |

  Keystrokes go to the front window. Before every key, the script checks that the panel is
  still in front and still on the same profile tab, and stops if not.
- **LOAD FROM DEVICE** is the only mouse click. Before clicking, the script asks Windows what
  is under that point and only clicks if it is the button.
- **The panel has no sign of unapplied edits.** APPLY looks the same either way.
