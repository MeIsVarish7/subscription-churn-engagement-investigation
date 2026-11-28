@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" ( echo Run setup.bat first. & pause & exit /b 1 )
pushd backend
"..\.venv\Scripts\python.exe" -m scripts.verify_mongo
popd
pause
endlocal
