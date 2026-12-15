@echo off
setlocal
cd /d "%~dp0"
if exist "%LOCALAPPDATA%\Programs\Python\Python312\pythonw.exe" (
    start "MusicCut" "%LOCALAPPDATA%\Programs\Python\Python312\pythonw.exe" "%~dp0musiccut.py"
    exit /b
)
where pythonw.exe >nul 2>&1
if not errorlevel 1 (
    start "MusicCut" pythonw.exe "%~dp0musiccut.py"
    exit /b
)
where py.exe >nul 2>&1
if not errorlevel 1 (
    py -3 "%~dp0musiccut.py"
    if not errorlevel 1 exit /b
)
echo Python 3.10 or later with Tkinter is required: https://www.python.org/downloads/windows/
pause
