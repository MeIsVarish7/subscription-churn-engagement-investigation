@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" ( echo Run setup.bat first. & pause & exit /b 1 )
echo Rebuilding the demo dataset (reads MongoDB source collections if configured, otherwise the bundled ZIP)...
pushd backend
"..\.venv\Scripts\python.exe" -m scripts.build_demo
popd
pause
endlocal
