@echo off
setlocal
set "PROJECT_ROOT=%~dp0"
set "LOCAL_PYTHON=%PROJECT_ROOT%.venv\Scripts\python.exe"
if not exist "%LOCAL_PYTHON%" (
  for %%I in ("%PROJECT_ROOT%..") do set "PARENT_DIR=%%~fI"
  set "LOCAL_PYTHON=%PARENT_DIR%\.venv\Scripts\python.exe"
)
if exist "%LOCAL_PYTHON%" (
  set "PYTHON_EXE=%LOCAL_PYTHON%"
) else (
  set "PYTHON_EXE=C:\Users\jayas\AppData\Local\Programs\Python\Python311\python.exe"
)
cd /d "%~dp0"
"%PYTHON_EXE%" -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
