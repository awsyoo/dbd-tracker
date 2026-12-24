@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" scripts\publish_clean.py
) else (
  py -3.12 scripts\publish_clean.py
)
set "result=%errorlevel%"
pause
exit /b %result%
