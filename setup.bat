@echo off
setlocal
cd /d "%~dp0"
echo.
echo === Subscope setup ===
echo.

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (where python >nul 2>nul && set "PY=python")
if not defined PY (
  echo Python was not found. Install Python 3.10 or newer from https://www.python.org/downloads/
  echo and tick "Add python.exe to PATH" during installation, then run this file again.
  pause
  exit /b 1
)
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)"
if errorlevel 1 (
  echo Python 3.10 or newer is required.
  %PY% --version
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo Creating virtual environment...
  %PY% -m venv .venv
  if errorlevel 1 ( echo Could not create the virtual environment. & pause & exit /b 1 )
)

echo Installing dependencies (first time takes a minute or two)...
".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 ( echo Dependency installation failed. Check your internet connection. & pause & exit /b 1 )

if not exist ".env" (
  copy ".env.example" ".env" >nul
  echo Created .env  ^(add your MongoDB details there when you are ready^)
)

echo.
echo Preparing the demo dataset (about 30 seconds)...
pushd backend
"..\.venv\Scripts\python.exe" -m scripts.build_demo
set "BUILD_ERR=%errorlevel%"
popd
if not "%BUILD_ERR%"=="0" (
  echo.
  echo The demo dataset could not be built. See the message above.
  pause
  exit /b 1
)

echo.
echo Setup complete. Double-click start.bat to launch Subscope.
pause
endlocal
