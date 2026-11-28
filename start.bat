@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo First-time setup is required. Running setup.bat ...
  call setup.bat
  if errorlevel 1 exit /b 1
)
".venv\Scripts\python.exe" run.py
if errorlevel 1 pause
endlocal
