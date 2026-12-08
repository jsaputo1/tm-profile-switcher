@echo off
rem Builds the portable "dist\T598 Profile Switcher.exe" (one file, no console).
rem Needs the venv with the dev requirements:
rem   .venv\Scripts\python -m pip install -r requirements-dev.txt
setlocal
cd /d "%~dp0"

rem comtypes writes Python wrappers for Windows' UI Automation the first time
rem pywinauto is imported. Make sure they exist so they get bundled; the exe
rem can't generate them itself.
.venv\Scripts\python -c "import pywinauto" || goto :error

rem --collect-submodules comtypes.gen   bundle those generated wrappers
rem --windowed                          no console window
.venv\Scripts\python -m PyInstaller --noconfirm --clean --onefile --windowed ^
    --name "T598 Profile Switcher" ^
    --collect-submodules comtypes.gen ^
    gui.py || goto :error

echo.
echo Built: dist\T598 Profile Switcher.exe
exit /b 0

:error
echo.
echo Build failed.
exit /b 1
