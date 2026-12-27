@echo off
setlocal
cd /d "%~dp0.."
py -3.12 -m venv .venv-build
if errorlevel 1 goto fail
".venv-build\Scripts\python.exe" -m pip install -r requirements.txt -r installer\requirements-build.txt
if errorlevel 1 goto fail
".venv-build\Scripts\python.exe" scripts\build_installer.py
if errorlevel 1 goto fail
echo Installer built in release\.
pause
exit /b 0
:fail
echo Build failed. Install 64-bit Python 3.12 and Inno Setup 6, then retry.
pause
exit /b 1
