@echo off
setlocal
rem Starts AION as a desktop app (own window, tray icon, Ctrl+Shift+Space hotkey).
rem Build the interface once first:  cd frontend && npm run build
set "PROJECT_ROOT=%~dp0"
set "PYTHON_EXE=%PROJECT_ROOT%.venv\Scripts\python.exe"
if not exist "%PYTHON_EXE%" (
  for %%I in ("%PROJECT_ROOT%..") do set "PYTHON_EXE=%%~fI\.venv\Scripts\python.exe"
)
if not exist "%PYTHON_EXE%" set "PYTHON_EXE=python"
cd /d "%~dp0"
if not exist "frontend\dist\index.html" (
  echo Building the AION interface...
  pushd frontend
  call npm run build
  popd
)
"%PYTHON_EXE%" -m backend.desktop.app
