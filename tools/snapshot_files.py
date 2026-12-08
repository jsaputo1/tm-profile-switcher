"""
Find out whether My Thrustmaster Panel writes profile data to disk.

Usage (from the repo root, venv active or not, only the stdlib is used):

    python tools/snapshot_files.py before     # take a snapshot
    ...change ONE setting in the panel...
    python tools/snapshot_files.py after      # snapshot again and print the diff

It records size, modified time and a SHA-256 of every file in the places the
panel could plausibly store data, plus the HKCU\\Software\\Thrustmaster registry
values. Nothing is modified; this is read-only.
"""

import hashlib
import json
import os
import sys
import winreg
from pathlib import Path

LOCALAPPDATA = Path(os.environ["LOCALAPPDATA"])

# Folders to watch. The package folder is the important one; the others are
# cheap to include and rule out other storage locations.
WATCH_DIRS = [
    LOCALAPPDATA / "Packages" / "GuillemotCorporationS.A.MyThrustmasterPanel_8xwe70zhjb9zg",
    Path(os.environ.get("ProgramData", r"C:\ProgramData")),  # filtered below
    Path(r"C:\Program Files\Guillemot"),
]
REG_ROOT = r"Software\Thrustmaster"

# Skip big, irrelevant files (firmware images, installers) to keep it fast.
SKIP_SUFFIXES = {".exe", ".tmf"}

OUT_DIR = Path(__file__).resolve().parent.parent / "dumps"


def file_entries():
    entries = {}
    for root in WATCH_DIRS:
        if not root.exists():
            continue
        for dirpath, _dirs, files in os.walk(root):
            # In ProgramData, only look inside Thrustmaster/Guillemot folders.
            if root.name.lower() == "programdata":
                low = dirpath.lower()
                if "thrustmaster" not in low and "guillemot" not in low:
                    continue
            for name in files:
                p = Path(dirpath) / name
                if p.suffix.lower() in SKIP_SUFFIXES:
                    continue
                try:
                    st = p.stat()
                except OSError:
                    continue
                try:
                    digest = hashlib.sha256(p.read_bytes()).hexdigest()
                except OSError as e:  # locked files (e.g. the User.dat hive)
                    digest = f"<unreadable: {e.__class__.__name__}>"
                entries[str(p)] = {"size": st.st_size, "mtime": st.st_mtime, "sha256": digest}
    return entries


def registry_entries():
    """Recursively read every value under HKCU\\Software\\Thrustmaster."""
    out = {}

    def walk(path):
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, path)
        except OSError:
            return
        with key:
            i = 0
            while True:
                try:
                    name, value, _type = winreg.EnumValue(key, i)
                except OSError:
                    break
                out[f"HKCU\\{path}\\{name}"] = repr(value)
                i += 1
            i = 0
            while True:
                try:
                    sub = winreg.EnumKey(key, i)
                except OSError:
                    break
                walk(f"{path}\\{sub}")
                i += 1

    walk(REG_ROOT)
    return out


def snapshot():
    return {"files": file_entries(), "registry": registry_entries()}


def diff(a, b, label):
    changed = False
    for k in sorted(set(a) | set(b)):
        if k not in a:
            print(f"  [{label}] ADDED    {k}")
        elif k not in b:
            print(f"  [{label}] REMOVED  {k}")
        elif a[k] != b[k]:
            print(f"  [{label}] CHANGED  {k}")
        else:
            continue
        changed = True
    return changed


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ("before", "after"):
        print(__doc__)
        sys.exit(1)

    OUT_DIR.mkdir(exist_ok=True)
    before_path = OUT_DIR / "snapshot_before.json"
    snap = snapshot()

    if sys.argv[1] == "before":
        before_path.write_text(json.dumps(snap, indent=1))
        print(f"Saved {len(snap['files'])} files, {len(snap['registry'])} registry values -> {before_path}")
        print("Now change one setting in the panel, then run:  python tools/snapshot_files.py after")
        return

    before = json.loads(before_path.read_text())
    (OUT_DIR / "snapshot_after.json").write_text(json.dumps(snap, indent=1))
    print("Differences since 'before':")
    f = diff(before["files"], snap["files"], "file")
    r = diff(before["registry"], snap["registry"], "reg")
    if not (f or r):
        print("  none: the setting change did not touch any watched file or registry value.")


if __name__ == "__main__":
    main()
