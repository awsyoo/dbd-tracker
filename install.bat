@echo off
setlocal
cd /d "%~dp0"
py -3.12 --version >nul 2>&1
if errorlevel 1 (
  echo Install 64-bit Python 3.12 from https://www.python.org/downloads/
  echo Or run: winget install -e --id Python.Python.3.12
  echo Then run install.bat again.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  py -3.12 -m venv .venv
  if errorlevel 1 goto fail
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt -r requirements-qt.txt
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -m pip check
if errorlevel 1 goto fail
echo Installation completed. Run start.bat.
pause
exit /b 0
:fail
echo Installation failed. See the error above.
pause
exit /b 1
