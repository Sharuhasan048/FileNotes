import ctypes
from ctypes import wintypes
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import zipfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
CATALOG_PATH = BASE_DIR / "catalog.json"
CONFIG_PATH = BASE_DIR / "config.json"
HOVER_DELAY = 0.45
POLL_INTERVAL = 0.12
TEXT_EXTS = {".ino", ".py", ".cpp", ".c", ".h", ".m", ".js", ".ts", ".md", ".txt"}

# Win32 RegisterHotKey constants
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312
HOTKEY_ID = 1

KEY_CODES: dict[str, int] = {
    "apps": 0x5D,       # Context Menu key (between right Alt and Ctrl)
    "menu": 0x5D,
    "space": 0x20,
    "insert": 0x2D,
    "pause": 0x13,
    "scrolllock": 0x91,
    **{f"f{i}": 0x6F + i for i in range(1, 13)},
    # Win32 virtual-key codes for A-Z match uppercase ASCII (0x41-0x5A).
    **{chr(c).lower(): c for c in range(ord("A"), ord("Z") + 1)},
    **{str(d): ord(str(d)) for d in range(10)},
}
MOD_MAP = {"alt": MOD_ALT, "ctrl": MOD_CONTROL, "control": MOD_CONTROL, "shift": MOD_SHIFT}
DEFAULT_HOTKEY = "apps"


def load_hotkey_spec() -> str:
    if not CONFIG_PATH.exists():
        CONFIG_PATH.write_text(json.dumps({"hotkey": DEFAULT_HOTKEY}, indent=2), encoding="utf-8")
        return DEFAULT_HOTKEY
    try:
        cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        return str(cfg.get("hotkey", DEFAULT_HOTKEY)).strip().lower() or DEFAULT_HOTKEY
    except (OSError, json.JSONDecodeError):
        return DEFAULT_HOTKEY


def parse_hotkey(spec: str) -> tuple[int, int]:
    """Parses strings like 'apps', 'alt+q', or 'ctrl+alt+n' into (modifiers, vk_code)."""
    parts = [p.strip().lower() for p in spec.split("+") if p.strip()]
    if not parts:
        raise ValueError("Empty hotkey")
    mods = MOD_NOREPEAT
    for m in parts[:-1]:
        if m not in MOD_MAP:
            raise ValueError(f"Unknown modifier: {m}")
        mods |= MOD_MAP[m]
    key = parts[-1]
    if key not in KEY_CODES:
        raise ValueError(f"Unknown key: {key}")
    return mods, KEY_CODES[key]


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
        folder_norm = os.path.normcase(str(Path(folder)))
        name_lower = item_name.lower()
        for full_path, note in self.data.items():
            p = Path(full_path)
            if os.path.normcase(str(p.parent)) == folder_norm:
                if p.name.lower() == name_lower or p.stem.lower() == name_lower:
                    return note
        return None

    def set(self, target_path: str, note: str):
        self.reload()
        clean_path = str(Path(target_path))
        norm = os.path.normcase(clean_path)
        self.data = {k: v for k, v in self.data.items() if os.path.normcase(k) != norm}
        clean_note = note.strip()
        if clean_note:
            self.data[clean_path] = clean_note
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)
        self._mtime = 0.0
        self.reload()
        if os.path.isdir(clean_path):
            clear_folder_desktop_ini(clean_path)


def clear_folder_desktop_ini(folder_path: str):
    """Removes FileNotes' desktop.ini so Windows Explorer doesn't show a duplicate tooltip."""
    ini_path = Path(folder_path) / "desktop.ini"
    try:
        if ini_path.is_file() and "InfoTip=" in ini_path.read_text(encoding="utf-16", errors="ignore"):
            flags = 0x08000000
            subprocess.run(["attrib", "-h", "-s", str(ini_path)], capture_output=True, creationflags=flags)
            ini_path.unlink(missing_ok=True)
            subprocess.run(["attrib", "-s", folder_path], capture_output=True, creationflags=flags)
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


def _url_to_path(location_url: str) -> str | None:
    if not location_url or not location_url.lower().startswith("file:///"):
        return None
    raw = urllib.parse.unquote(location_url[8:]).replace("/", "\\")
    return raw if os.path.exists(raw) else None


def check_hotkeys(custom_specs: list[str] | None = None):
    """Tests candidate hotkeys on this Windows session so the user can pick a free one."""
    user32 = ctypes.windll.user32
    candidates = [
        ("apps (Menu key between right Alt & Ctrl)", "apps"),
        ("alt+q", "alt+q"),
        ("ctrl+alt+n", "ctrl+alt+n"),
        ("f9", "f9"),
        ("alt+space (avoid: overrides window menu)", "alt+space"),
    ]
    for spec in custom_specs or []:
        candidates.append((spec, spec))
    for label, spec in candidates:
        try:
            mods, vk = parse_hotkey(spec)
        except ValueError as err:
            print(f"{label:48} -> INVALID ({err})")
            continue
        ok = bool(user32.RegisterHotKey(None, 99, mods, vk))
        if ok:
            user32.UnregisterHotKey(None, 99)
        print(f"{label:48} -> {'FREE' if ok else 'IN USE / RESERVED'}")


def run_app():
    import tkinter as tk
    import pythoncom
    import uiautomation as auto
    import win32com.client
    import win32con
    import win32event
    import win32gui

    # Keep the mutex handle alive for the full process lifetime so Windows never releases it early.
    _mutex = win32event.CreateMutex(None, False, "Global\\FileNotesSingleInstanceMutex")
    if ctypes.windll.kernel32.GetLastError() == 183:
        return

    def get_active_tab_title(hwnd: int) -> str | None:
        try:
            win = auto.ControlFromHandle(hwnd)
            for ctrl, _ in auto.WalkControl(win, maxDepth=6):
                if ctrl.ControlTypeName == "TabItemControl":
                    sel = ctrl.GetSelectionItemPattern()
                    if sel and sel.IsSelected:
                        return ctrl.Name
        except Exception:
            pass
        return None

    def _find_shell_window(hwnd: int):
        shell = win32com.client.Dispatch("Shell.Application")
        matches = []
        for w in shell.Windows():
            try:
                if int(w.HWND) == hwnd:
                    matches.append(w)
            except Exception:
                continue
        if not matches:
            return None
        if len(matches) == 1:
            return matches[0]
        tab_title = get_active_tab_title(hwnd)
        if tab_title:
            for w in matches:
                try:
                    folder_path = _url_to_path(w.LocationURL) or w.Document.Folder.Self.Path
                    if Path(folder_path).name.lower() == tab_title.lower() or folder_path.lower().startswith(tab_title.lower()):
                        return w
                except Exception:
                    continue
        return matches[-1]

    def get_selected_path() -> str | None:
        hwnd = win32gui.GetForegroundWindow()
        cls = win32gui.GetClassName(hwnd)
        if cls == "CabinetWClass":
            pythoncom.CoInitialize()
            try:
                w = _find_shell_window(hwnd)
                if w:
                    items = w.Document.SelectedItems()
                    if items.Count > 0:
                        p = items.Item(0).Path
                        if os.path.exists(p):
                            return p
            except Exception:
                pass
            finally:
                pythoncom.CoUninitialize()
        try:
            focused = auto.GetFocusedControl()
            while focused and focused.ControlTypeName != "ListItemControl":
                focused = focused.GetParentControl()
            if focused and focused.Name:
                folder = get_folder_for_hwnd(hwnd)
                if folder:
                    candidate = os.path.join(folder, focused.Name)
                    if os.path.exists(candidate):
                        return candidate
                    for entry in os.scandir(folder):
                        if entry.name.lower() == focused.Name.lower() or Path(entry.name).stem.lower() == focused.Name.lower():
                            return entry.path
        except Exception:
            pass
        return None

    def get_folder_for_hwnd(hwnd: int) -> str | None:
        cls = win32gui.GetClassName(hwnd)
        if cls in ("Progman", "WorkerW"):
            return str(Path.home() / "Desktop")
        if cls == "CabinetWClass":
            pythoncom.CoInitialize()
            try:
                w = _find_shell_window(hwnd)
                if w:
                    p = _url_to_path(w.LocationURL) or w.Document.Folder.Self.Path
                    if p and os.path.isdir(p):
                        return p
            except Exception:
                pass
            finally:
                pythoncom.CoUninitialize()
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

    def get_native_tooltip_bottom(x: int, y: int) -> int | None:
        bottom = None

        def _enum_cb(hwnd, _):
            nonlocal bottom
            if win32gui.IsWindowVisible(hwnd) and win32gui.GetClassName(hwnd) == "tooltips_class32":
                l, t, r, b = win32gui.GetWindowRect(hwnd)
                if (l - 120) <= x <= (r + 120) and (t - 120) <= y <= (b + 120):
                    bottom = b

        try:
            win32gui.EnumWindows(_enum_cb, None)
        except Exception:
            pass
        return bottom

    catalog = Catalog(CATALOG_PATH)
    root = tk.Tk()
    root.withdraw()

    tip = tk.Toplevel(root)
    tip.overrideredirect(True)
    tip.attributes("-topmost", True)
    tip.configure(bg="#2D3139", highlightbackground="#6B7280", highlightthickness=1)
    tip_label = tk.Label(
        tip, text="", bg="#2D3139", fg="#F9FAFB", font=("Segoe UI", 9, "bold"),
        justify="left", wraplength=340, padx=10, pady=5, bd=0,
    )
    tip_label.pack()
    tip.withdraw()

    editor_open = False

    def show_tip(x: int, y: int, text: str):
        tip_label.config(text=text)
        tip.update_idletasks()
        w = tip.winfo_reqwidth()
        h = tip.winfo_reqheight()
        screen_w = root.winfo_screenwidth()
        screen_h = root.winfo_screenheight()

        pos_x = max(8, min(x + 12, screen_w - w - 8))
        pos_y = y - h - 14
        if pos_y < 8:
            native_bottom = get_native_tooltip_bottom(x, y)
            pos_y = min((native_bottom + 6) if native_bottom else (y + 24), screen_h - h - 8)

        tip.geometry(f"+{pos_x}+{pos_y}")
        tip.deiconify()
        try:
            tip_hwnd = int(tip.wm_frame(), 16)
            win32gui.SetWindowPos(
                tip_hwnd, win32con.HWND_TOPMOST, pos_x, pos_y, 0, 0,
                win32con.SWP_NOSIZE | win32con.SWP_NOACTIVATE | win32con.SWP_SHOWWINDOW,
            )
        except Exception:
            pass

    def open_editor(target_path: str):
        nonlocal editor_open
        if editor_open:
            return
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

        btns = tk.Frame(win, bg="#202020")
        btns.pack(fill="x", padx=12, pady=(4, 10))

        def close_win(_e=None):
            nonlocal editor_open
            editor_open = False
            win.destroy()

        def save(event=None):
            if event is not None and (event.state & 0x0001):
                return None
            catalog.set(target_path, txt.get("1.0", "end"))
            close_win()
            return "break"

        def autofill():
            s = local_auto_suggest(target_path)
            if s:
                txt.delete("1.0", "end")
                txt.insert("1.0", s)

        tk.Button(btns, text="Auto-Fill (Local)", command=autofill, bg="#3A3A3A", fg="#FFFFFF", bd=0, padx=10, pady=4).pack(side="left")
        tk.Button(btns, text="Cancel", command=close_win, bg="#3A3A3A", fg="#FFFFFF", bd=0, padx=10, pady=4).pack(side="right", padx=(6, 0))
        tk.Button(btns, text="Save (Enter)", command=save, bg="#0078D4", fg="#FFFFFF", bd=0, padx=12, pady=4).pack(side="right")

        txt.bind("<Return>", save)
        win.bind("<Control-Return>", save)
        win.bind("<Escape>", close_win)
        win.protocol("WM_DELETE_WINDOW", close_win)
        win.lift()
        win.focus_force()
        txt.focus_set()

    def hotkey_loop():
        user32 = ctypes.windll.user32
        registered = False
        for spec in (load_hotkey_spec(), "alt+q", "ctrl+alt+n"):
            try:
                mods, vk = parse_hotkey(spec)
                if user32.RegisterHotKey(None, HOTKEY_ID, mods, vk):
                    registered = True
                    break
            except ValueError:
                continue
        if not registered:
            return
        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
                if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID and not editor_open:
                    target = get_selected_path()
                    if target:
                        root.after(0, open_editor, target)
        finally:
            user32.UnregisterHotKey(None, HOTKEY_ID)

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
                    item_ctrl = ctrl
                    for _ in range(4):
                        if not item_ctrl or item_ctrl.ControlTypeName == "ListItemControl":
                            break
                        item_ctrl = item_ctrl.GetParentControl()
                    target_ctrl = item_ctrl if (item_ctrl and item_ctrl.ControlTypeName == "ListItemControl") else ctrl
                    if not target_ctrl or target_ctrl.ControlTypeName not in ("ListItemControl", "TextControl", "EditControl") or not target_ctrl.Name:
                        continue
                    folder = get_folder_for_hwnd(hwnd)
                    if not folder:
                        continue
                    note = catalog.find_in_folder(folder, target_ctrl.Name)
                    if note:
                        shown_for = (folder, target_ctrl.Name)
                        root.after(0, show_tip, x, y, note)
                except Exception:
                    pass

    threading.Thread(target=hotkey_loop, daemon=True).start()
    threading.Thread(target=hover_loop, daemon=True).start()
    root.mainloop()


def self_test():
    assert parse_hotkey("apps") == (MOD_NOREPEAT, 0x5D)
    assert parse_hotkey("alt+q") == (MOD_ALT | MOD_NOREPEAT, 0x51)
    assert parse_hotkey("ctrl+alt+n") == (MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, 0x4E)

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

        cat.set(str(ino), "ESP32 balance firmware")
        assert cat.find_in_folder(str(tmp), "file1") == "ESP32 balance firmware"
        cat.set(str(ino), "")
        assert cat.get(str(ino)) is None
    print("FileNotes self-test passed.")


if __name__ == "__main__":
    if "--test" in sys.argv:
        self_test()
    elif "--check-keys" in sys.argv:
        idx = sys.argv.index("--check-keys")
        check_hotkeys(sys.argv[idx + 1 :])
    else:
        run_app()
