@echo off
setlocal
cd /d "%~dp0"
git --version >nul 2>&1
if errorlevel 1 goto no_git
git rev-parse --is-inside-work-tree >nul 2>&1
if errorlevel 1 goto no_repo
echo Close DBD Tracker before updating. Press Ctrl+C to cancel.
pause
git diff --quiet
if errorlevel 1 goto dirty
git diff --cached --quiet
if errorlevel 1 goto dirty
git pull --ff-only
if errorlevel 1 goto fail
if not exist ".venv\Scripts\python.exe" (
  call install.bat
  if errorlevel 1 goto fail
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt -r requirements-qt.txt
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -m pip check
if errorlevel 1 goto fail
".venv\Scripts\python.exe" tracker.py --version
if errorlevel 1 goto fail
echo Update completed. Run start.bat.
pause
exit /b 0
:no_git
echo Git for Windows is required: https://git-scm.com/download/win
goto fail
:no_repo
echo This folder must be a clone of the Git repository.
goto fail
:dirty
echo Local source changes found. Commit or back them up first.
:fail
echo Update was not completed. See the error above.
pause
exit /b 1
