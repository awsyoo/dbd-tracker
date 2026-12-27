# Windows installer

The recommended distribution is `DBD-Tracker-<version>-Windows-x64-Setup.exe` from the official GitHub Releases. It is generated on Windows using PyInstaller (onedir, windowed) and Inno Setup 6. Python, OCR models, native libraries and Tk are bundled. Nothing is installed into the game directory.

## Users

The installer runs per user, without elevation, and defaults to `%LOCALAPPDATA%\Programs\DBD Tracker`. It registers a Start-menu shortcut and optionally a desktop shortcut; uninstall using Windows Settings. The standard profile is `%LOCALAPPDATA%\DBDTracker`, independent of the installation directory. Reinstallation, updates and uninstallation preserve the profile.

Close an existing BAT-based copy before starting the new app. On a fresh profile, the app offers to import a previous portable folder containing `config.json` and `data/dbd.sqlite`. It copies the SQLite database consistently, copies settings, local reference/overlay files and the Google credential when present, and leaves original files untouched. An existing profile is never automatically merged or replaced. If two old profiles exist, back them up and choose which one to migrate before first launch.

The installer is unsigned. Only download it from the official repository. Automatic updates accept an exact versioned asset from the official stable release and verify its size and SHA-256 digest from the GitHub Releases API before launching it. This is a download integrity check, not an Authenticode signature.

## Developer build

1. Install 64-bit Python 3.12 and Inno Setup 6 on Windows.
2. Run `installer/build.bat` (or install both requirements files into a clean environment and run `python scripts/build_installer.py`).
3. Find the installer in `release/`. The standalone distribution is in `dist/DBDTracker/`.
4. The build includes only an explicit list of tracked recognition assets and the packaged dependencies, not match data, settings, credentials or user-imported map artwork.

GitHub Actions runs tests on Windows, builds the installer, installs it to a temporary path with spaces, initializes the packaged OCR, reinstalls it, and uninstalls it while checking that a test profile remains unchanged. Non-main runs upload a downloadable Actions artifact without publishing a release. On a main-branch push, a new version is released only after tests and installer checks pass.

Native packaging and installation cannot be validated by the Linux unit tests. Test the actual installer, Start-menu shortcut and first-run wizard on Windows before calling a release production-ready.
