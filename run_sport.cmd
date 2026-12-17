@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
if not exist ".venv\Scripts\python.exe" (
  echo Python environment not found. Run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" "sport_auto.py" %*
echo.
pause
endlocal
