import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
CATALOG_PATH = BASE_DIR / "catalog.json"
HOTKEY = "alt+n"
HOVER_DELAY = 0.40
POLL_INTERVAL = 0.12
TEXT_EXTS = {".ino", ".py", ".cpp", ".c", ".h", ".m", ".js", ".ts", ".md", ".txt"}


class Catalog:
    def __init__(self, path: Path):
        self.path = path
        self._mtime = 0.0
        self.data: dict[str, str] = {}
        self.lookup: dict[str, str] = {}
        if not self.path.exists():
            self.path.write_text("{}", encoding="utf-8")
        self.reload()

    def reload(self):
        try:
            mtime = self.path.stat().st_mtime
            if mtime != self._mtime:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                self.data = {str(Path(k)): str(v) for k, v in raw.items()}
                self.lookup = {os.path.normcase(k): v for k, v in self.data.items()}
                self._mtime = mtime
        except (OSError, json.JSONDecodeError):
            pass

    def get(self, target_path: str) -> str | None:
        self.reload()
        return self.lookup.get(os.path.normcase(str(Path(target_path))))

    def find_in_folder(self, folder: str, item_name: str) -> str | None:
        self.reload()
        direct = self.get(os.path.join(folder, item_name))
        if direct:
            return direct
        # Fallback matches stem when Windows Explorer hides file extensions.
        folder_norm = os.path.normcase(str(Path(folder)))
        name_lower = item_name.lower()
        for full_path, note in self.data.items():
            p = Path(full_path)
            if os.path.normcase(str(p.parent)) == folder_norm:
                if p.name.lower() == name_lower or p.stem.lower() == name_lower:
                    return note
        return None

    def set(self, target_path: str, note: str, sync_ini: bool = True):
        self.reload()
        clean_path = str(Path(target_path))
        norm = os.path.normcase(clean_path)
        self.data = {k: v for k, v in self.data.items() if os.path.normcase(k) != norm}
        clean_note = note.strip()
        if clean_note:
            self.data[clean_path] = clean_note
        # Atomic replace prevents catalog corruption on crash or concurrent AI edits.
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)
        self._mtime = 0.0
        self.reload()
        if sync_ini and os.path.isdir(clean_path):
            sync_folder_desktop_ini(clean_path, clean_note)


def sync_folder_desktop_ini(folder_path: str, note: str):
    ini_path = Path(folder_path) / "desktop.ini"
    try:
        if not note:
            return
        one_line = " ".join(note.splitlines())[:250]
        content = f"[.ShellClassInfo]\r\nConfirmFileOp=0\r\nInfoTip={one_line}\r\n"
        flags = 0x08000000  # CREATE_NO_WINDOW
        if ini_path.exists():
            subprocess.run(["attrib", "-h", "-s", str(ini_path)], capture_output=True, creationflags=flags)
        ini_path.write_text(content, encoding="utf-16")
        subprocess.run(["attrib", "+h", "+s", str(ini_path)], capture_output=True, creationflags=flags)
        subprocess.run(["attrib", "+s", folder_path], capture_output=True, creationflags=flags)
    except OSError:
        pass


def _extract_md_summary(text: str) -> str:
    m = re.search(r"^description:\s*['\"]?(.+?)['\"]?\s*$", text, re.MULTILINE | re.IGNORECASE)
    if m:
        return m.group(1).strip()[:280]
    lines = [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith(("---", "#", "!["))]
    return " ".join(lines[:3])[:280]


def local_auto_suggest(target_path: str) -> str:
    p = Path(target_path)
    if not p.exists():
        return ""
    if p.is_file() and p.suffix.lower() in TEXT_EXTS:
        try:
            lines = p.read_text(encoding="utf-8", errors="ignore").splitlines()[:25]
            comments = []
            for line in lines:
                s = line.strip()
                if s.startswith(("//", "#", "*", "/*", "%")):
                    cleaned = re.sub(r"^[/#*%\s]+", "", s).strip("*/ ")
                    if cleaned:
                        comments.append(cleaned)
                elif comments:
                    break
            return " ".join(comments)[:280] if comments else f"Code file ({p.suffix})"
        except OSError:
            return ""
    if p.is_file() and p.suffix.lower() == ".zip":
        try:
            with zipfile.ZipFile(p, "r") as zf:
                names = zf.namelist()
                for doc in ("skill.md", "readme.md"):
                    match = next((n for n in names if n.lower().endswith(doc)), None)
                    if match:
                        return _extract_md_summary(zf.read(match).decode("utf-8", errors="ignore"))
                top = sorted({n.split("/")[0] for n in names})[:5]
                return f"ZIP ({len(names)} items): {', '.join(top)}"
        except (OSError, zipfile.BadZipFile):
            return ""
    if p.is_dir():
        for doc_name in ("SKILL.md", "README.md", "readme.md"):
            doc = p / doc_name
            if doc.is_file():
                return _extract_md_summary(doc.read_text(encoding="utf-8", errors="ignore"))
        items = [x.name for x in p.iterdir() if x.name.lower() != "desktop.ini"][:6]
        return f"Contains: {', '.join(items)}" if items else "Empty folder"
    return ""


def run_app():
    import tkinter as tk
    import keyboard
    import uiautomation as auto
    import win32clipboard
    import win32gui

    # shortcut: uses Explorer's Ctrl+Shift+C to grab the selected path; upgrade to Shell COM IShellWindows if clipboard timing flakes.
    def get_selected_path() -> str | None:
        old_clip = None
        try:
            win32clipboard.OpenClipboard()
            if win32clipboard.IsClipboardFormatAvailable(win32clipboard.CF_UNICODETEXT):
                old_clip = win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT)
            win32clipboard.EmptyClipboard()
        except Exception:
            pass
        finally:
            try:
                win32clipboard.CloseClipboard()
            except Exception:
                pass

        time.sleep(0.15)
        keyboard.send("ctrl+shift+c")
        time.sleep(0.18)

        copied = None
        try:
            win32clipboard.OpenClipboard()
            if win32clipboard.IsClipboardFormatAvailable(win32clipboard.CF_UNICODETEXT):
                copied = win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT)
            if old_clip is not None:
                win32clipboard.EmptyClipboard()
                win32clipboard.SetClipboardText(old_clip, win32clipboard.CF_UNICODETEXT)
        except Exception:
            pass
        finally:
            try:
                win32clipboard.CloseClipboard()
            except Exception:
                pass

        if copied:
            first = copied.splitlines()[0].strip().strip('"')
            if os.path.exists(first):
                return first
        return None

    # shortcut: reads Explorer/File-Picker address bar via UIA; upgrade to IShellWindows if Windows changes the toolbar control name.
    def get_folder_for_hwnd(hwnd: int) -> str | None:
        cls = win32gui.GetClassName(hwnd)
        if cls in ("Progman", "WorkerW"):
            return str(Path.home() / "Desktop")
        if cls in ("CabinetWClass", "#32770"):
            try:
                win = auto.ControlFromHandle(hwnd)
                for ctrl, _ in auto.WalkControl(win, maxDepth=10):
                    if ctrl.ControlTypeName == "ToolBarControl" and ctrl.Name.startswith("Address: "):
                        addr = ctrl.Name.replace("Address: ", "", 1).strip()
                        if os.path.isdir(addr):
                            return addr
            except Exception:
                pass
        return None

    catalog = Catalog(CATALOG_PATH)
    root = tk.Tk()
    root.withdraw()

    tip = tk.Toplevel(root)
    tip.overrideredirect(True)
    tip.attributes("-topmost", True)
    tip.configure(bg="#1E1E1E")
    tip_label = tk.Label(
        tip, text="", bg="#1E1E1E", fg="#F3F3F3", font=("Segoe UI", 9),
        justify="left", wraplength=360, padx=10, pady=6, relief="solid", bd=1,
    )
    tip_label.pack()
    tip.withdraw()

    editor_open = False

    def show_tip(x: int, y: int, text: str):
        tip_label.config(text=text)
        tip.geometry(f"+{x + 18}+{y + 22}")
        tip.deiconify()

    def open_editor(target_path: str):
        nonlocal editor_open
        editor_open = True
        tip.withdraw()

        win = tk.Toplevel(root)
        win.title(f"Note - {Path(target_path).name}")
        win.attributes("-topmost", True)
        win.configure(bg="#202020")
        win.geometry("460x210")

        tk.Label(win, text=target_path, bg="#202020", fg="#9E9E9E", font=("Segoe UI", 8), anchor="w").pack(fill="x", padx=12, pady=(10, 4))
        txt = tk.Text(win, height=6, bg="#2B2B2B", fg="#FFFFFF", insertbackground="#FFFFFF", font=("Segoe UI", 10), wrap="word", bd=0, padx=8, pady=6)
        txt.pack(fill="both", expand=True, padx=12, pady=4)
        txt.insert("1.0", catalog.get(target_path) or "")
        txt.focus_set()

        btns = tk.Frame(win, bg="#202020")
        btns.pack(fill="x", padx=12, pady=(4, 10))

        def close_win(_e=None):
            nonlocal editor_open
            editor_open = False
            win.destroy()

        def save(_e=None):
            catalog.set(target_path, txt.get("1.0", "end"))
            close_win()

        def autofill():
            s = local_auto_suggest(target_path)
            if s:
                txt.delete("1.0", "end")
                txt.insert("1.0", s)

        tk.Button(btns, text="Auto-Fill (Local)", command=autofill, bg="#3A3A3A", fg="#FFFFFF", bd=0, padx=10, pady=4).pack(side="left")
        tk.Button(btns, text="Cancel", command=close_win, bg="#3A3A3A", fg="#FFFFFF", bd=0, padx=10, pady=4).pack(side="right", padx=(6, 0))
        tk.Button(btns, text="Save (Ctrl+Enter)", command=save, bg="#0078D4", fg="#FFFFFF", bd=0, padx=12, pady=4).pack(side="right")

        win.bind("<Control-Return>", save)
        win.bind("<Escape>", close_win)
        win.protocol("WM_DELETE_WINDOW", close_win)

    def trigger_editor():
        if editor_open:
            return
        def worker():
            target = get_selected_path()
            if target:
                root.after(0, open_editor, target)
        threading.Thread(target=worker, daemon=True).start()

    def hover_loop():
        with auto.UIAutomationInitializerInThread():
            last_pos = (0, 0)
            still_since = time.time()
            shown_for = None
            while True:
                time.sleep(POLL_INTERVAL)
                if editor_open:
                    continue
                x, y = win32gui.GetCursorPos()
                if abs(x - last_pos[0]) > 4 or abs(y - last_pos[1]) > 4:
                    last_pos = (x, y)
                    still_since = time.time()
                    if shown_for is not None:
                        shown_for = None
                        root.after(0, tip.withdraw)
                    continue
                if shown_for is not None or (time.time() - still_since) < HOVER_DELAY:
                    continue
                hwnd = win32gui.GetAncestor(win32gui.WindowFromPoint((x, y)), 2)
                if win32gui.GetClassName(hwnd) not in ("CabinetWClass", "Progman", "WorkerW", "#32770"):
                    continue
                try:
                    ctrl = auto.ControlFromPoint(x, y)
                    if not ctrl or ctrl.ControlTypeName not in ("ListItemControl", "TextControl", "EditControl") or not ctrl.Name:
                        continue
                    folder = get_folder_for_hwnd(hwnd)
                    if not folder:
                        continue
                    note = catalog.find_in_folder(folder, ctrl.Name)
                    if note:
                        shown_for = (folder, ctrl.Name)
                        root.after(0, show_tip, x, y, note)
                except Exception:
                    pass

    keyboard.add_hotkey(HOTKEY, trigger_editor)
    threading.Thread(target=hover_loop, daemon=True).start()
    root.mainloop()


def self_test():
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        cat = Catalog(tmp / "catalog.json")
        ino = tmp / "file1.ino"
        ino.write_text("// PID balance controller for ESP32\nvoid setup() {}\n", encoding="utf-8")
        assert "PID balance controller" in local_auto_suggest(str(ino))

        zpath = tmp / "demo.zip"
        with zipfile.ZipFile(zpath, "w") as zf:
            zf.writestr("SKILL.md", "---\nname: demo\ndescription: Local test skill\n---\n")
        assert local_auto_suggest(str(zpath)) == "Local test skill"

        cat.set(str(ino), "ESP32 balance firmware", sync_ini=False)
        assert cat.find_in_folder(str(tmp), "file1") == "ESP32 balance firmware"
        cat.set(str(ino), "", sync_ini=False)
        assert cat.get(str(ino)) is None
    print("FileNotes self-test passed.")


if __name__ == "__main__":
    if "--test" in sys.argv:
        self_test()
    else:
        run_app()
