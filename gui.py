"""
T598 Profile Switcher: a window on top of panel.py and bank.py.

    .venv\\Scripts\\pythonw gui.py        (or double-click "TM Profile Switcher.bat")

Shows which bank file is in each wheel profile, lets you compare a profile
with a file, export a profile to the bank, and fill a bank file into profile
1, 2 or 3. It never clicks APPLY: you do that in the panel.

How it's built: tkinter for the window (comes with Python). All UI automation
runs on ONE background thread (Worker), so the window stays responsive.
pywinauto is imported only on that thread, because it sets up Windows COM for
the thread that imports it. The window talks to the worker through queues.
"""

import ctypes
import json
import os
import queue
import threading
import tkinter as tk
import traceback
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

import bank
from bank import BankError
from fields import SETTINGS, nice_label

APP_DIR = Path(__file__).resolve().parent
CONFIG_FILE = APP_DIR / "settings.json"  # remembers the bank folder (git-ignored)
SLOTS = ("1", "2", "3")

COLORS = {"info": "#333333", "busy": "#1a5fb4", "ok": "#26803a", "warn": "#b35c00",
          "error": "#c01c28", "muted": "#888888"}


# ---------------------------------------------------------------- settings file

def load_config():
    try:
        return json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_config(cfg):
    CONFIG_FILE.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- automation jobs
# Each job runs on the worker thread and gets the panel module plus a
# report(message) function for progress. Return values go back to the window.

def job_peek(panel, report):
    """Which profile is on screen, and its values. Reads only: no keys, no switching."""
    p = panel.Panel()
    return p.slot(), p.read_all()


def job_scan(panel, report):
    p = panel.Panel()
    p.bring_to_front()
    report("Scanning profiles 1, 2 and 3 (about 15 seconds). Keep the panel in front "
           "and don't click anything...")
    profiles = p.read_profiles(SLOTS)
    return p.slot(), profiles


def job_read_slot(panel, report, slot):
    """One profile's values; switches there and back if it isn't on screen."""
    p = panel.Panel()
    if p.slot() == slot:
        return p.read_all()
    p.bring_to_front()
    report(f"Reading profile {slot} (switching there and back)...")
    return p.read_profiles([slot])[slot]


def job_export(panel, report, slot, load_first):
    p = panel.Panel()
    if p.slot() == slot:
        if load_first:
            report("Clicking LOAD FROM DEVICE...")
            p.load_from_device()
        values = p.read_all()
    else:
        p.bring_to_front()
        report(f"Reading profile {slot} (switching there and back)...")
        values = p.read_profiles([slot])[slot]
    unread = [nice_label(k) for k, v in values.items() if v is None]
    if unread:
        raise panel.PanelError(f"Could not read: {', '.join(unread)}. Nothing was saved.")
    return values


def job_load(panel, report, name, slot):
    target, _note = bank.load(name)
    p = panel.Panel()
    bad = [f'{nice_label(k)}: "{v}" is not an option ({", ".join(p.options(k))})'
           for k, v in target.items() if SETTINGS[k][1] == "choice" and v not in p.options(k)]
    if bad:
        raise BankError(f"{name}.json has problems:\n  " + "\n  ".join(bad))
    p.bring_to_front()
    if p.slot() != slot:
        report(f"Switching to profile {slot}...")
        p.select_slot(slot)
    report(f"Filling {name}.json into profile {slot}. Keep the panel in front and "
           f"don't click anything...")
    for key in sorted(target, key=lambda k: k != "mode"):  # MODE first: it may be a preset
        p.set(key, target[key], slot)
    return target, p.read_all()


class Worker:
    """Runs jobs one at a time on its own thread."""

    def __init__(self, to_ui):
        self.jobs = queue.Queue()
        self.to_ui = to_ui
        threading.Thread(target=self._run, daemon=True).start()

    def submit(self, job, args, on_done):
        self.jobs.put((job, args, on_done))

    def _run(self):
        import panel  # pywinauto + COM, on this thread only
        while True:
            job, args, on_done = self.jobs.get()
            try:
                result = job(panel, self._report, *args)
                self.to_ui.put(("done", on_done, result, None))
            except (panel.PanelError, BankError) as e:
                self.to_ui.put(("done", on_done, None, str(e)))
            except Exception:
                self.to_ui.put(("done", on_done, None,
                                "Something unexpected went wrong:\n\n" + traceback.format_exc(limit=4)))

    def _report(self, message):
        self.to_ui.put(("status", message))


# ---------------------------------------------------------------- the window

class App:
    def __init__(self, root):
        self.root = root
        root.title("T598 Profile Switcher")
        root.minsize(720, 520)
        root.report_callback_exception = self._crash

        self.to_ui = queue.Queue()
        self.worker = Worker(self.to_ui)
        self.busy = False
        self.buttons = []          # disabled while a job runs
        self.on_screen = None      # profile the panel shows, as last seen
        self.values = {}           # slot -> values last read
        self.filled = {}           # slot -> bank name filled in but maybe not applied

        self.cfg = load_config()
        folder_note = self._use_saved_folder()

        self._build()
        self.refresh_bank()
        root.after(100, self._poll)
        if folder_note:
            self.say(folder_note, "warn")
        # Look at the panel once at startup (reads only, changes nothing).
        self.run(job_peek, (), self._peek_done, "Looking for the panel...", quiet_errors=True)

    # ------------------------------------------------------------ layout

    def _build(self):
        pad = {"padx": 8, "pady": 4}
        outer = ttk.Frame(self.root, padding=10)
        outer.pack(fill="both", expand=True)

        # Bank folder
        top = ttk.Frame(outer)
        top.pack(fill="x")
        ttk.Label(top, text="Bank folder:").pack(side="left")
        self.folder_var = tk.StringVar(value=str(bank.folder()))
        ttk.Entry(top, textvariable=self.folder_var, state="readonly").pack(
            side="left", fill="x", expand=True, padx=6)
        self._button(top, "Change...", self.change_folder).pack(side="left")
        self._button(top, "Open", self.open_folder).pack(side="left", padx=(4, 0))

        # Wheel profiles
        prof = ttk.LabelFrame(outer, text="Wheel profiles", padding=8)
        prof.pack(fill="x", pady=(10, 0))
        bar = ttk.Frame(prof)
        bar.grid(row=0, column=0, columnspan=5, sticky="w", pady=(0, 6))
        self._button(bar, "Check profile on screen", self.check_on_screen).pack(side="left")
        self._button(bar, "Scan all 3 profiles", self.scan).pack(side="left", padx=6)
        ttk.Label(bar, text="(scanning switches the wheel's active profile, then back)",
                  foreground=COLORS["muted"]).pack(side="left")

        self.row_text, self.row_label, self.row_marker = {}, {}, {}
        for i, slot in enumerate(SLOTS, start=1):
            ttk.Label(prof, text=f"Profile {slot}", font=("Segoe UI", 10, "bold")).grid(
                row=i, column=0, sticky="w", **pad)
            self.row_text[slot] = tk.StringVar(value="Not checked yet")
            self.row_label[slot] = tk.Label(prof, textvariable=self.row_text[slot], anchor="w",
                                            fg=COLORS["muted"], font=("Segoe UI", 10))
            self.row_label[slot].grid(row=i, column=1, sticky="we", **pad)
            self.row_marker[slot] = ttk.Label(prof, text="", foreground=COLORS["busy"])
            self.row_marker[slot].grid(row=i, column=2, sticky="w")
            self._button(prof, "Compare...", lambda s=slot: self.compare(s)).grid(row=i, column=3, **pad)
            self._button(prof, "Export...", lambda s=slot: self.export(s)).grid(row=i, column=4, **pad)
        prof.columnconfigure(1, weight=1)

        # Bank
        bk = ttk.LabelFrame(outer, text="Bank", padding=8)
        bk.pack(fill="both", expand=True, pady=(10, 0))
        lst = ttk.Frame(bk)
        lst.pack(side="left", fill="both", expand=True)
        self.listbox = tk.Listbox(lst, height=10, activestyle="none", font=("Segoe UI", 10),
                                  exportselection=False)
        scroll = ttk.Scrollbar(lst, orient="vertical", command=self.listbox.yview)
        self.listbox.configure(yscrollcommand=scroll.set)
        self.listbox.pack(side="left", fill="both", expand=True)
        scroll.pack(side="left", fill="y")
        self.listbox.bind("<<ListboxSelect>>", self._on_select)

        side = ttk.Frame(bk)
        side.pack(side="left", fill="y", padx=(10, 0))
        ttk.Label(side, text="Load selected file into:").pack(anchor="w")
        for slot in SLOTS:
            self._button(side, f"Profile {slot}", lambda s=slot: self.load(s)).pack(fill="x", pady=2)
        ttk.Separator(side).pack(fill="x", pady=8)
        self._button(side, "Refresh list", self.refresh_bank).pack(fill="x")
        self.note_var = tk.StringVar()
        ttk.Label(side, textvariable=self.note_var, wraplength=170, foreground=COLORS["muted"]).pack(
            anchor="w", pady=(10, 0))

        # Status line
        self.status_var = tk.StringVar()
        self.status = tk.Label(outer, textvariable=self.status_var, anchor="w", justify="left",
                               wraplength=680, font=("Segoe UI", 10))
        self.status.pack(fill="x", pady=(10, 0))
        self.root.bind("<Configure>", lambda e: self.status.configure(
            wraplength=max(300, self.root.winfo_width() - 40)))

    def _button(self, parent, text, command):
        b = ttk.Button(parent, text=text, command=command)
        self.buttons.append(b)
        return b

    # ------------------------------------------------------------ messages

    def say(self, message, kind="info"):
        self.status_var.set(message)
        self.status.configure(fg=COLORS[kind])

    def error(self, title, message):
        self.say(message.splitlines()[0], "error")
        messagebox.showerror(title, message, parent=self.root)

    def _crash(self, exc, value, tb):
        """Errors in the window's own code: show them instead of dying silently."""
        messagebox.showerror("Unexpected error", "".join(traceback.format_exception(exc, value, tb)))

    # ------------------------------------------------------------ running jobs

    def run(self, job, args, on_done, busy_message, quiet_errors=False):
        """Start a job on the worker. on_done(result) runs only on success;
        errors are shown here (in the status line only if quiet_errors)."""
        if self.busy:
            return
        self.busy = True
        for b in self.buttons:
            b.state(["disabled"])
        self.say(busy_message, "busy")

        def finished(result, err):
            if err is None:
                on_done(result)
            elif quiet_errors:
                self.say(err, "error")
            else:
                self.error("Couldn't finish", err)
        self.worker.submit(job, args, finished)

    def _poll(self):
        """Pick up messages from the worker (tkinter must only be used on this thread)."""
        try:
            while True:
                msg = self.to_ui.get_nowait()
                if msg[0] == "status":
                    self.say(msg[1], "busy")
                else:
                    _, finished, result, err = msg
                    self.busy = False
                    for b in self.buttons:
                        b.state(["!disabled"])
                    self._come_back()
                    finished(result, err)
        except queue.Empty:
            pass
        self.root.after(100, self._poll)

    def _come_back(self):
        """Bring this window back to the front after the panel had focus."""
        self.root.deiconify()
        self.root.attributes("-topmost", True)
        self.root.after(300, lambda: self.root.attributes("-topmost", False))
        self.root.focus_force()

    def then_with_screen(self, next_step):
        """Check which profile is on screen (reads only), then next_step(slot)."""
        def done(result):
            self._peek_done(result, announce=False)
            self.say("Ready.", "muted")  # replaced if next_step starts a job
            next_step(self.on_screen)
        self.run(job_peek, (), done, "Checking the panel...")

    def ok_to_switch(self, target, back):
        if self.on_screen == target:
            return True
        how = (f"switch the panel to profile {target}, then back to profile {self.on_screen}"
               if back else f"switch the panel to profile {target} and stay there")
        return messagebox.askyesno(
            "Switch profile?",
            f"The panel is on profile {self.on_screen}. This will {how}.\n\n"
            f"Switching also changes the wheel's active profile.\n\nContinue?", parent=self.root)

    # ------------------------------------------------------------ profile rows

    def show_row(self, slot):
        """Describe what's in a profile: the matching bank file(s), or the closest."""
        if slot in self.filled:
            text, kind = f"{self.filled[slot]}.json filled in, not applied yet", "busy"
        elif slot not in self.values:
            text, kind = "Not checked yet", "muted"
        else:
            matches, closest, _broken = bank.find_matches(self.values[slot])
            if matches:
                text, kind = ", ".join(f"{m}.json" for m in matches), "ok"
            elif closest:
                n = closest[1]
                text = f"No match (closest: {closest[0]}.json, {n} difference{'s' if n != 1 else ''})"
                kind = "warn"
            else:
                text, kind = "No match", "warn"
        self.row_text[slot].set(text)
        self.row_label[slot].configure(fg=COLORS[kind])
        for s in SLOTS:
            self.row_marker[s].configure(text="< on screen" if s == self.on_screen else "")

    def _peek_done(self, result, announce=True):
        slot, values = result
        self.on_screen = slot
        if slot in SLOTS:
            self.values[slot] = values
            self.filled.pop(slot, None)
        for s in SLOTS:
            self.show_row(s)
        if announce:
            if slot in SLOTS:
                self.say(f"Panel found, showing profile {slot}. (Read as the panel shows it, "
                         f"including any unapplied edits.)", "ok")
            else:
                self.say(f"Panel found, but it shows profile {slot}. Select 1, 2 or 3 in the panel.", "warn")

    def check_on_screen(self):
        self.run(job_peek, (), self._peek_done, "Reading the profile on screen...")

    def scan(self):
        def go(_slot):
            if not messagebox.askyesno(
                    "Scan all 3 profiles?",
                    "The panel will switch through profiles 1, 2 and 3 and then back to "
                    f"profile {self.on_screen}. This changes the wheel's active profile while it "
                    "runs (about 15 seconds).\n\nKeep the panel in front and don't click anything "
                    "until it's done. Continue?", parent=self.root):
                self.say("Scan cancelled.")
                return
            self.run(job_scan, (), self._scan_done, "Scanning...")
        self.then_with_screen(go)

    def _scan_done(self, result):
        back_on, profiles = result
        self.on_screen = back_on
        self.values.update(profiles)
        self.filled.clear()
        for s in SLOTS:
            self.show_row(s)
        _m, _c, broken = bank.find_matches({})
        msg = f"Scan done. The panel is back on profile {back_on}."
        if broken:
            msg += " Skipped unreadable files: " + ", ".join(f"{n}.json" for n in broken)
        self.say(msg, "warn" if broken else "ok")

    # ------------------------------------------------------------ bank list

    def selected_file(self):
        sel = self.listbox.curselection()
        return self.listbox.get(sel[0])[:-5] if sel else None  # strip ".json"

    def refresh_bank(self):
        keep = self.selected_file()
        self.listbox.delete(0, "end")
        for name in bank.names():
            self.listbox.insert("end", f"{name}.json")
            if name == keep:
                self.listbox.selection_set("end")
        self.note_var.set("" if bank.names() else "The bank is empty. Use Export... to add a profile.")
        for s in SLOTS:
            self.show_row(s)

    def _on_select(self, _event=None):
        name = self.selected_file()
        if not name:
            return
        try:
            values, note = bank.load(name)
            self.note_var.set(note or f"{len(values)} settings")
        except BankError as e:
            self.note_var.set(str(e))

    def _use_saved_folder(self):
        saved = self.cfg.get("bank_folder")
        if not saved:
            return None
        try:
            bank.set_folder(saved)
        except BankError:
            return f"The saved bank folder {saved} no longer exists, so the default folder is used."
        return None

    def change_folder(self):
        path = filedialog.askdirectory(parent=self.root, title="Choose the bank folder",
                                       initialdir=str(bank.folder()), mustexist=True)
        if not path:
            return
        try:
            bank.set_folder(path)
        except BankError as e:
            self.error("Bank folder", str(e))
            return
        self.cfg["bank_folder"] = str(Path(path))
        save_config(self.cfg)
        self.folder_var.set(str(bank.folder()))
        self.refresh_bank()
        self.say(f"Bank folder set to {bank.folder()} ({len(bank.names())} files).", "ok")

    def open_folder(self):
        bank.folder().mkdir(exist_ok=True)
        os.startfile(bank.folder())

    def pick_bank_file(self, action):
        name = self.selected_file()
        if not name:
            messagebox.showinfo(action, "Select a file in the Bank list first.", parent=self.root)
            return None
        try:
            bank.load(name)  # check the file before touching the panel
        except BankError as e:
            self.error(action, str(e))
            return None
        return name

    # ------------------------------------------------------------ compare

    def compare(self, slot):
        name = self.pick_bank_file("Compare")
        if not name:
            return

        def go(_screen):
            on_screen = self.on_screen == slot
            if not self.ok_to_switch(slot, back=True):
                return

            def done(values):
                self.values[slot] = values
                self.show_row(slot)
                self.say(f"Compared profile {slot} with {name}.json.", "ok")
                CompareWindow(self, slot, name, values, on_screen)
            self.run(job_read_slot, (slot,), done, f"Reading profile {slot}...")
        self.then_with_screen(go)

    # ------------------------------------------------------------ export

    def export(self, slot):
        raw = simpledialog.askstring(f"Export profile {slot}", "Name for the new bank file:",
                                     parent=self.root)
        if raw is None:
            return
        try:
            name = bank.check_name(raw)
        except BankError as e:
            self.error("Export", str(e))
            return
        if bank.path_of(name).exists() and not messagebox.askyesno(
                "Overwrite?", f"{name}.json already exists in the bank. Replace it?", parent=self.root):
            return
        note = simpledialog.askstring("Export", f"Note for {name}.json (optional):", parent=self.root) or ""

        def go(_screen):
            load_first = False
            if self.on_screen == slot:
                answer = messagebox.askyesnocancel(
                    "Read from the wheel first?",
                    f"Profile {slot} is on screen. Click LOAD FROM DEVICE first, so you export "
                    f"what is on the wheel?\n\nYes: load from the wheel (discards unapplied edits "
                    f"in the panel).\nNo: export what the panel shows now.", parent=self.root)
                if answer is None:
                    return
                load_first = answer
            elif not self.ok_to_switch(slot, back=True):
                return

            def done(values):
                try:
                    path = bank.save(name, values, note, overwrite=True)
                except (BankError, OSError) as e:
                    self.error("Export", f"Could not save {name}.json: {e}")
                    return
                self.values[slot] = values
                self.filled.pop(slot, None)
                self.refresh_bank()
                self.say(f"Profile {slot} exported to {path}.", "ok")
                messagebox.showinfo("Exported", f"Profile {slot} saved as {name}.json.", parent=self.root)
            self.run(job_export, (slot, load_first), done, f"Exporting profile {slot}...")
        self.then_with_screen(go)

    # ------------------------------------------------------------ load

    def load(self, slot):
        name = self.pick_bank_file("Load")
        if not name:
            return

        def go(_screen):
            stay = "" if self.on_screen == slot else (
                f"\n\nThe panel will switch from profile {self.on_screen} to profile {slot} and stay "
                f"there. Switching also changes the wheel's active profile.")
            if not messagebox.askyesno(
                    "Load into profile?",
                    f"Fill {name}.json into profile {slot}?{stay}\n\nThe panel will come to the front "
                    f"and settings will be typed in (about 25 seconds). Don't click anything until "
                    f"it's done. Nothing is sent to the wheel until you click APPLY in the panel.",
                    parent=self.root):
                return
            self.run(job_load, (name, slot), lambda r: self._load_done(name, slot, *r),
                     f"Loading {name}.json into profile {slot}...")
        self.then_with_screen(go)

    def _load_done(self, name, slot, target, actual):
        self.on_screen = slot
        self.values[slot] = actual
        wrong = [k for k in target if actual.get(k) != target[k]]
        if wrong:
            self.filled.pop(slot, None)
            self.show_row(slot)
            lines = "\n".join(f"  {nice_label(k)}: wanted {target[k]}, panel shows {actual.get(k)}"
                              for k in wrong)
            self.say(f"{len(wrong)} setting(s) did not take. Nothing was sent to the wheel.", "error")
            messagebox.showwarning("Some settings did not take",
                                   f"{len(wrong)} setting(s) in profile {slot} did not match {name}.json:"
                                   f"\n\n{lines}\n\nFix them by hand in the panel, or try again. "
                                   f"Nothing has been sent to the wheel.", parent=self.root)
            return
        self.filled[slot] = name
        self.show_row(slot)
        self.say(f"All {len(target)} settings from {name}.json are filled into profile {slot}. "
                 f"Click APPLY in the panel to write them.", "ok")
        messagebox.showinfo("Loaded",
                            f"All {len(target)} settings from {name}.json are filled into "
                            f"profile {slot}, and every one was checked.\n\nNothing has been sent to "
                            f"the wheel yet. Review the panel, then click APPLY to write it, or "
                            f"LOAD FROM DEVICE to discard.\n\nAfter you APPLY, click "
                            f"\"Check profile on screen\" to confirm.", parent=self.root)


class CompareWindow:
    """One row per setting: the profile's value, the file's value, same or different."""

    def __init__(self, app, slot, name, values, on_screen):
        file_values, _note = bank.load(name)
        rows = bank.compare_rows(values, file_values)
        win = tk.Toplevel(app.root)
        win.title(f"Profile {slot} vs {name}.json")
        win.transient(app.root)
        frame = ttk.Frame(win, padding=10)
        frame.pack(fill="both", expand=True)

        same = sum(r[3] == "same" for r in rows)
        diff = sum(r[3] == "different" for r in rows)
        summary = f"{same} same, {diff} different"
        if same + diff < len(rows):
            summary += f", {len(rows) - same - diff} not in the file"
        ttk.Label(frame, text=f"Profile {slot} vs {name}.json: {summary}",
                  font=("Segoe UI", 10, "bold")).pack(anchor="w")
        if on_screen:
            ttk.Label(frame, text="Profile read as the panel shows it, including any unapplied edits.",
                      foreground=COLORS["muted"]).pack(anchor="w")

        cols = ("setting", "profile", "file", "status")
        tree = ttk.Treeview(frame, columns=cols, show="headings", height=len(rows))
        for col, title, width in zip(cols, ("Setting", f"Profile {slot}", f"{name}.json", ""),
                                     (150, 110, 140, 110)):
            tree.heading(col, text=title)
            tree.column(col, width=width, anchor="w" if col in ("setting", "status") else "center")
        tree.tag_configure("different", background="#ffe1e1")
        tree.tag_configure("not in file", foreground=COLORS["muted"])
        for key, pv, fv, status in rows:
            tree.insert("", "end", values=(nice_label(key), "-" if pv is None else pv,
                                           "-" if fv is None else fv,
                                           "" if status == "same" else status),
                        tags=(status,))
        tree.pack(fill="both", expand=True, pady=8)

        buttons = ttk.Frame(frame)
        buttons.pack(fill="x")
        if diff:
            def load_it():
                win.destroy()
                app.listbox.selection_clear(0, "end")
                idx = bank.names().index(name)
                app.listbox.selection_set(idx)
                app.load(slot)
            ttk.Button(buttons, text=f"Load {name}.json into profile {slot}...", command=load_it).pack(side="left")
        ttk.Button(buttons, text="Close", command=win.destroy).pack(side="right")


def main():
    # Sharp text on scaled displays, and the same pixel coordinates that UI
    # Automation reports (needed for the LOAD FROM DEVICE click check).
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        pass
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
