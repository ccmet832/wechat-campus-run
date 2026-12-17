@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto install
echo Creating Python virtual environment...
py -3 -m venv .venv
if errorlevel 1 python -m venv .venv
if not exist ".venv\Scripts\python.exe" (
  echo Failed to create the virtual environment.
  echo Install 64-bit Python 3.10 or newer and try again.
  pause
  exit /b 1
)
:install
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
  echo Dependency installation failed.
  pause
  exit /b 1
)
echo.
echo Setup complete. Put wmpfdebugger.exe into the wmpfdebugger folder, then run run_sport.cmd.
pause
endlocal
