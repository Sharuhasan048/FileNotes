# FileNotes

Lightweight Windows background utility that displays a clean, concise hover badge with your custom note over **any folder, `.zip` archive, or file** (`.ino`, `.py`, `.pdf`, etc.) across all drives (`C:`, `D:`, `E:`, Desktop, and Open/Save file pickers).

Notes live in a single plain `catalog.json` next to the script, so local AI agents (like Antigravity or Claude) can read and write descriptions without scanning your whole drive.

## One-Click / AI-Assisted Setup

Run `setup.bat` (or ask your local AI agent to clone the repo and run `setup.bat`):

```powershell
git clone https://github.com/Sharuhasan048/FileNotes.git
cd FileNotes
.\setup.bat
```

`setup.bat` installs Python (via `winget` if missing), installs `uiautomation` and `pywin32`, runs `--test`, registers a Startup shortcut so FileNotes runs automatically after every reboot, and starts it silently in the background.

## Usage

- **Add / Edit a note:** Left-click any file, `.zip`, or folder in File Explorer (or a File Picker) and press the **Menu / Context key** (`apps`, the single key between right `Alt` and `Ctrl`).
- **Save / Newline:** Press **`Enter`** to save immediately (or **`Shift + Enter`** to add a new line). Leaving the box blank removes the note.
- **On-demand Auto-Fill (100% local, zero API):** Click **Auto-Fill (Local)** to pull leading comments from code files (`.ino`, `.py`, `.cpp`, etc.) or the `SKILL.md` / `README.md` description from folders and `.zip` archives.
- **View on hover:** Rest your cursor on the item for ~0.45 seconds. Your concise note pops up cleanly above the cursor while Windows' native InfoTip stays below it.

## Customizing Your Hotkey (Checking Key Availability)

Not every keyboard has a Menu (`apps`) key, and some apps reserve shortcuts. Check which hotkeys are free on your PC before changing anything:

```powershell
python file_notes.pyw --check-keys
```

You can also test any custom combination directly:

```powershell
python file_notes.pyw --check-keys alt+w f8 ctrl+shift+m
```

To use a different key, open `config.json` (created automatically next to `file_notes.pyw`), change `"hotkey"`, and restart FileNotes:

```json
{
  "hotkey": "alt+q"
}
```

Supported keys: `apps` (Menu key), `a`-`z`, `0`-`9`, `f1`-`f12`, `insert`, `pause`, `scrolllock`, `space`, combined with `alt`, `ctrl`, or `shift` (e.g., `alt+q`, `f9`, `ctrl+alt+n`).

> **Note:** Avoid `alt+space`—even though `--check-keys` reports it as `FREE`, Windows apps handle `Alt + Space` internally for the window Move/Minimize/Close menu, so claiming it overrides that menu across Explorer and browsers.

## Local AI Bridge (Antigravity / Claude)

Add this rule to your local AI agent instructions (adjusting the path to where you cloned the repo):

> Before scanning local directories, read `D:\EXTENTIONS\FileNotes\catalog.json` to see existing descriptions of folders, `.zip` archives, and files. Whenever you create or inspect a new tool, skill, or firmware file, add a concise 1-line summary for its full Windows path in `D:\EXTENTIONS\FileNotes\catalog.json`.

Any edit an agent writes to `catalog.json` is picked up automatically on your next hover.

## License

MIT License — see [LICENSE](LICENSE).
