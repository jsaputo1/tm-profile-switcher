# tm-profile-switcher

Keep any number of Thrustmaster T598 force feedback setups (per game or car) as JSON
files in a bank. Load one into **profile 1, 2 or 3** of *My Thrustmaster Panel* using
UI automation. The script fills in the controls and stops there: you click APPLY yourself.

Changes in the panel only reach the wheel when **APPLY** is clicked. **LOAD FROM DEVICE**
discards unapplied edits and shows what the wheel actually holds.

## Setup

Run this in a normal (non-admin) terminal, the same privilege level as the panel:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

## The window

Double-click **TM Profile Switcher.bat**, or run `.venv\Scripts\pythonw gui.py`. Open the
panel on the **T598 Settings** page first.

| Part | What it does |
| --- | --- |
| **Bank folder** | Where your profile files live. **Change...** picks another folder, and the choice is remembered in `settings.json`, which is git-ignored. **Open** shows it in Explorer. |
| **Wheel profiles** | One row per profile: the matching bank file, or `No match (closest: X.json, N differences)`. **Check profile on screen** reads the one the panel shows, without switching. **Scan all 3 profiles** switches through 1–3 and back. |
| **Compare...** | A table of the profile against the file selected in the bank list. Differences are highlighted, and there is a button to load the file. |
| **Export...** | Saves the profile to the bank under a name you choose, with an optional note. |
| **Load selected file into Profile 1/2/3** | Fills the file into that profile and checks every setting. The row then says "filled in, not applied yet". Click APPLY in the panel, then **Check profile on screen**. |

Every action that would switch the panel's profile asks first. Errors and confirmations
appear as dialogs, and the line at the bottom shows progress. While settings are being typed
in, the panel comes to the front: don't click anything until it's done.

## Portable exe

`build.bat` makes **dist\T598 Profile Switcher.exe**, a single file of about 13 MB that
runs without Python installed. Copy it anywhere. It keeps `bank\` and `settings.json` in its
own folder, so the tool and your profiles travel together.

```powershell
.venv\Scripts\python -m pip install -r requirements-dev.txt   # once: adds PyInstaller
.\build.bat
```

The exe isn't code-signed, so on first run Windows SmartScreen may say "Windows protected
your PC". Click **More info → Run anyway**. It starts in about 2 s, because a one-file exe
unpacks itself on each launch.

## Command line

The same actions are available from a terminal:
```powershell
.venv\Scripts\python tm.py list                       # bank files
.venv\Scripts\python tm.py scan                       # which bank file is in profiles 1, 2, 3
.venv\Scripts\python tm.py compare F125-PC --slot 2   # profile 2 vs bank/F125-PC.json
.venv\Scripts\python tm.py load F125-PC --slot 3      # fill bank/F125-PC.json into profile 3
.venv\Scripts\python tm.py export GT7-PS5 --slot 1    # save profile 1 as bank/GT7-PS5.json
```

Leave out the name or `--slot` to be asked.

| Command | What it does |
| --- | --- |
| `scan` | Reads profiles 1–3 and prints `Profile 1 - X.json`, or `No match (closest: Y.json, 2 differences)`. |
| `compare` | One row per setting, marking each as same or different. |
| `load` | Sets each control, reads everything back and prints a wanted/panel table. Then click **APPLY** in the panel to write to the wheel, or **LOAD FROM DEVICE** to discard. |
| `export` | Saves a profile as it is on the wheel. If the profile is already on screen, it offers LOAD FROM DEVICE first, in case of unapplied edits. |

A bank file matches a profile when every setting in the file equals the profile's value.
Exported files contain all settings. A hand-written file that leaves some out matches on
the settings it has.

Settings are typed in with the keyboard. Keep the panel in front while `load` runs: if
another window comes to the front, it stops and says so.

**Switching profiles.** Selecting another profile tab also makes it the wheel's active
profile, so every command asks before it switches. Switching loads that profile from the
wheel, about 4 s per step. `scan`, `compare` and `export` switch back to the profile you
started on. `load` stays on the profile it filled in, so you can APPLY there. If the
profile on screen has unapplied edits, the panel asks whether to discard them. The tool
always cancels that dialog and stops, so your edits are never lost.
## The bank

`bank/` holds one JSON file per setup. The file name is the profile name. The folder is
git-ignored, so your own setups stay local. [examples/Example-GT3.json](examples/Example-GT3.json)
shows every setting: copy it into `bank/` to try it. Keys starting
with `_` (such as `_notes`) are ignored. A file may leave settings out; those stay as
they are in the panel.

```jsonc
// bank/F125-PC.json
{
  "_notes": "F1 25 (PC)",
  "master_gain": 90, "spring": 0, "wheel_damper": 0,    // 0-100
  "rotation_angle": 900,                                 // 140-1080
  "mode": "EXTREME", "friction": "OFF", "boost_low": "0" // option text as shown in the panel
}
```

The full list of keys, with each key's panel label and allowed options, is `SETTINGS` in
[panel.py](panel.py). Files are checked before anything in the panel changes: unknown keys,
out-of-range numbers, and options the panel doesn't offer are all reported.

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
- **The panel shows no sign of unapplied edits** (APPLY looks the same either way), but it
  tracks them. Switching tabs with unapplied edits opens an in-window "UNSAVED CHANGES" popup
  (Cancel / Continue / Close). Its Close button supports Invoke, so the script cancels it
  without the mouse.
- **Profile tabs** D/1/2/3: focus the selected tab, then Left/Right moves one tab. Each step
  makes that profile active on the wheel and reloads the page from the wheel, which takes about 4 s.
