@echo off
setlocal
cd /d "%~dp0"

echo [1/4] Checking Python...
where python >nul 2>&1
if errorlevel 1 (
    echo Installing Python 3 via winget...
    winget install -e --id Python.Python.3.13 --accept-package-agreements --accept-source-agreements
)

echo [2/4] Installing dependencies...
python -m pip install --quiet -r requirements.txt

echo [3/4] Running self-test...
python file_notes.pyw --test
if errorlevel 1 exit /b 1

echo [4/4] Registering auto-start on Windows boot and launching...
powershell -NoProfile -Command "$ws = New-Object -ComObject WScript.Shell; $s = $ws.CreateShortcut([Environment]::GetFolderPath('Startup') + '\FileNotes.lnk'); $s.TargetPath = (Get-Command pythonw).Source; $s.Arguments = '\"' + (Resolve-Path 'file_notes.pyw').Path + '\"'; $s.WorkingDirectory = (Get-Location).Path; $s.Save()"
start "" pythonw file_notes.pyw

echo FileNotes is running and set to auto-start on boot.
