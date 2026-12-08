@echo off
rem Puts an AION icon on the Desktop and in the Start menu.
cd /d "%~dp0"
set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" for %%I in ("%~dp0..") do set "PY=%%~fI\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" scripts\create_shortcut.py
pause
