@echo off
rem Starts the window without a console, using the project's venv.
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0gui.py"
