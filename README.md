# FileNotes

Lightweight Windows background utility that shows your custom notes alongside file/folder metadata in one unified hover popup across **any folder, `.zip` archive, or file** (`.ino`, `.py`, `.pdf`, etc.) on all drives (`C:`, `D:`, `E:`, Desktop, and Open/Save file pickers).

Notes live in a single plain `catalog.json` next to the script, so local AI agents (like Antigravity) can read and write descriptions without scanning your whole drive.

## Setup

1. Clone or download this repo anywhere (for example, `D:\EXTENTIONS\FileNotes`).
2. Install the 2 dependencies:
   ```powershell
   pip install -r requirements.txt
   ```
3. Run the self-check:
   ```powershell
   python file_notes.pyw --test
   ```
4. Start it silently: double-click `file_notes.pyw` (or run `start pythonw file_notes.pyw`).

## Usage

- **Add / Edit a note:** Left-click any file, `.zip`, or folder in File Explorer (or a File Picker) and press **`Ctrl + Alt + N`**.
- **Save:** Press **`Ctrl + Enter`** (or click **Save**). Leaving the box blank removes the note.
- **On-demand Auto-Fill (100% local, zero API):** Click **Auto-Fill (Local)** to pull leading comments from code files (`.ino`, `.py`, `.cpp`, etc.) or the `SKILL.md` / `README.md` description from folders and `.zip` archives.
- **View on hover:** Rest your cursor on the item for ~0.45 seconds. Your note and item metadata (size/modified date or folder item count) appear together in a single card positioned cleanly above the cursor so Windows' native tooltip never covers it.

## Auto-Start on Windows Boot (Optional)

If you don't add it to Startup, you'll need to double-click `file_notes.pyw` after each reboot. To run it automatically:

1. Press `Win + R`, type `shell:startup`, and press **Enter**.
2. Right-click `file_notes.pyw` → **Show more options** → **Create shortcut**, and move that shortcut into the Startup folder.

## Local AI Bridge (Antigravity / Agents)

Add this rule to your local AI agent instructions (adjusting the path to where you cloned the repo):

> Before scanning local directories, read `D:\EXTENTIONS\FileNotes\catalog.json` to see existing descriptions of folders, `.zip` archives, and files. Whenever you create or inspect a new tool, skill, or firmware file, add a concise 1-line summary for its full Windows path in `D:\EXTENTIONS\FileNotes\catalog.json`.

Any edit an agent writes to `catalog.json` is picked up automatically on your next hover.
