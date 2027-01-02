"""Build the standalone Windows x64 distribution and Inno Setup installer."""
from __future__ import annotations

import ast
import importlib.metadata
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
# Explicit allowlist prevents bundling local downloads or private screenshots.
ASSETS = ("catalog.json", "characters.json", "counter-digit-templates.json", "hud-state-signatures.json",
          "logo.ico", "logo.png", "perk-models-killer.tsv.gz", "perk-models-survivor.tsv.gz",
          "perk-names.ru.json", "perk-signatures.tsv", "timeline-hud-features.json", "timeline-icon-sources.json")


RELEASE_NOTES = ("CHANGELOG.md", "CHANGELOG.en.md")


def app_version():
    tree = ast.parse((ROOT / "dbd_tracker/tracker.py").read_text(encoding="utf-8"))
    value = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
                 and any(isinstance(t, ast.Name) and t.id == "VERSION" for t in n.targets))
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", value):
        raise ValueError("Invalid app version")
    return value


def installer_name(version):
    return f"DBD-Tracker-{version}-Windows-x64-Setup.exe"


def copy_notices(destination):
    """Include license/notice files from the build environment's installed distributions."""
    destination.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / "LICENSE", destination / "DBD-Tracker.txt")
    python_license = Path(sys.base_prefix) / "LICENSE.txt"
    if python_license.is_file():
        shutil.copyfile(python_license, destination / "Python.txt")
    for component in ("tcl8.6","tk8.6"):
        license_file=Path(sys.base_prefix)/"tcl"/component/"license.terms"
        if license_file.is_file():
            shutil.copyfile(license_file,destination/f"{component}.txt")
    for dist in importlib.metadata.distributions():
        name = dist.metadata.get("Name", "unknown")
        if not re.fullmatch(r"[\w.-]+", name):
            continue
        for item in dist.files or ():
            filename = item.name.casefold()
            is_dist_info = any(part.endswith(".dist-info") for part in item.parts)
            if not filename.startswith(("license","notice","copying")) and not (is_dist_info and "licenses" in item.parts):
                continue
            source = Path(dist.locate_file(item))
            if source.is_file():
                relative = Path(*item.parts)
                if relative.is_absolute() or ".." in relative.parts:
                    continue
                target = destination / name / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)


def find_iscc():
    candidates = [os.environ.get("ISCC"), shutil.which("ISCC.exe")]
    for env in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        if os.environ.get(env):
            candidates.append(str(Path(os.environ[env]) / "Inno Setup 6" / "ISCC.exe"))
            candidates.append(str(Path(os.environ[env]) / "Programs" / "Inno Setup 6" / "ISCC.exe"))
    return next((str(p) for p in candidates if p and Path(p).is_file()), None)


def build():
    if sys.platform != "win32" or struct.calcsize("P") != 8:
        raise SystemExit("Build on Windows with 64-bit Python 3.12.")
    iscc = find_iscc()
    if not iscc:
        raise SystemExit("Install Inno Setup 6 or set ISCC to its ISCC.exe path.")
    version = app_version()
    asset_args = []
    for name in RELEASE_NOTES:
        asset_args.extend(("--add-data", f"{ROOT / name}:."))
    for name in ASSETS:
        asset_args.extend(("--add-data", f"{ROOT / 'assets' / name}:assets"))
    asset_args.extend(("--add-data", f"{ROOT / 'assets' / 'calibration'}:assets/calibration"))
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
                    "--onedir", "--windowed", "--name", "DBDTracker",
                    "--icon", str(ROOT / "assets/logo.ico"), *asset_args,
                    "--collect-all", "rapidocr_onnxruntime",
                    "--recursive-copy-metadata", "rapidocr-onnxruntime",
                    "--collect-binaries", "onnxruntime",
                    "--collect-all", "windows_capture",
                    "--hidden-import", "keyring.backends.Windows",
                    "--copy-metadata", "keyring",
                    "--distpath", str(ROOT / "dist"), "--workpath", str(ROOT / "build"),
                    "--specpath", str(ROOT / "build"), str(ROOT / "tracker.py")],
                   cwd=ROOT, check=True)
    dist = ROOT / "dist/DBDTracker"
    copy_notices(dist / "licenses")
    subprocess.run([iscc, f"/DAppVersion={version}", str(ROOT / "installer/setup.iss")],
                   cwd=ROOT, check=True)
    print(ROOT / "release" / installer_name(version))


if __name__ == "__main__":
    build()
