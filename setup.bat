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
set "PYW_EXE="
for /f "delims=" %%P in ('where pythonw 2^>nul') do (
    if not defined PYW_EXE if exist "%%P" set "PYW_EXE=%%P"
)
if not defined PYW_EXE (
    for /f "delims=" %%P in ('python -c "import os, sys; p=os.path.join(os.path.dirname(sys.executable), 'pythonw.exe'); print(p if os.path.exists(p) else '')" 2^>nul') do (
        set "PYW_EXE=%%P"
    )
)
if not defined PYW_EXE set "PYW_EXE=pythonw.exe"

set "SCRIPT_PATH=%~dp0file_notes.pyw"
set "WORK_DIR=%~dp0"
set "WORK_DIR=%WORK_DIR:~0,-1%"

powershell -NoProfile -Command "$ws = New-Object -ComObject WScript.Shell; $s = $ws.CreateShortcut([Environment]::GetFolderPath('Startup') + '\FileNotes.lnk'); $s.TargetPath = $env:PYW_EXE; $s.Arguments = '\"' + $env:SCRIPT_PATH + '\"'; $s.WorkingDirectory = $env:WORK_DIR; $s.Save()"

taskkill /F /IM pythonw.exe >nul 2>&1
start "" "%PYW_EXE%" "%SCRIPT_PATH%"

echo FileNotes is running and set to auto-start on boot.
