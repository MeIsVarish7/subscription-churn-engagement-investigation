@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" ( echo Run setup.bat first. & pause & exit /b 1 )
".venv\Scripts\python.exe" -m pip install -r requirements-dev.txt >nul
pushd backend
"..\.venv\Scripts\python.exe" -m pytest tests -q
popd
pause
endlocal
