@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run install.bat first.
  pause
  exit /b 1
)
echo Close the old DBD Tracker before migrating.
".venv\Scripts\python.exe" -m scripts.migrate
if errorlevel 1 (
  echo Migration was not completed. Original files were not changed.
  pause
  exit /b 1
)
pause
