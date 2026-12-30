"""Update an existing clean Git installation to an official stable release."""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UPSTREAM = "https://github.com/awsyoo/dbd-tracker.git"
RELEASE_API = "https://api.github.com/repos/awsyoo/dbd-tracker/releases/latest"
RELEASE_PAGE = "https://github.com/awsyoo/dbd-tracker/releases"
MANIFEST_NAME = "update-manifest.json"


class UpdateRateLimited(RuntimeError):
    """GitHub API is unavailable and verified fallback metadata is missing."""


def fallback_tag(get):
    # GitHub redirects /latest only to a published stable release. Never
    # follow an arbitrary Location or infer a version from scraped page text.
    response = get(RELEASE_PAGE + "/latest", timeout=10, allow_redirects=False)
    location = response.headers.get("Location", "")
    prefix = RELEASE_PAGE + "/tag/"
    if response.status_code in (301, 302, 303, 307, 308) and location.startswith(prefix):
        tag = location[len(prefix):]
        if re.fullmatch(r"v(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)", tag):
            return tag
    raise UpdateRateLimited("GitHub API limit; official release could not be verified. Open the Releases page.")


def version_tuple(value):
    match = re.fullmatch(r"v?(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)", str(value))
    if not match:
        raise ValueError("Invalid stable version")
    return tuple(map(int, match.groups()))


def latest_release(current, get=None):
    if get is None:
        import requests
        get = requests.get
    response = get(RELEASE_API, timeout=10, headers={"Accept": "application/vnd.github+json"})
    if response.status_code in (403, 429):
        tag = fallback_tag(get)
        return tag if version_tuple(tag) > version_tuple(current) else None
    if response.status_code == 404:
        return None
    response.raise_for_status()
    release = response.json()
    tag = release.get("tag_name", "")
    if release.get("draft") or release.get("prerelease") or not tag.startswith("v"):
        return None
    return tag if version_tuple(tag) > version_tuple(current) else None


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True, text=True,
                          capture_output=True).stdout.strip()


def validate_checkout(root):
    root = Path(root).resolve()
    if Path(git(root, "rev-parse", "--show-toplevel")).resolve() != root:
        raise ValueError("This installation is not a Git clone of DBD Tracker.")
    if git(root, "status", "--porcelain", "--untracked-files=no"):
        raise ValueError("Local source changes found. Back them up before updating.")
    if git(root, "branch", "--show-current") != "main":
        raise ValueError("Automatic updates require the main branch.")


def update(root, tag):
    root = Path(root).resolve()
    version_tuple(tag)
    if not tag.startswith("v"):
        raise ValueError("Invalid release tag")
    validate_checkout(root)
    # Fetch the requested tag from the official repository, not an arbitrary
    # configured remote. A divergent checkout is never reset or overwritten.
    ref = "refs/tags/" + tag
    git(root, "fetch", "--no-tags", UPSTREAM, ref + ":" + ref)
    git(root, "merge-base", "--is-ancestor", "HEAD", ref)
    git(root, "merge", "--ff-only", ref)
    subprocess.run([sys.executable, "-m", "pip", "install", "-r", str(root/"requirements.txt")],
                   cwd=root, check=True)
    subprocess.run([sys.executable, "-m", "pip", "check"], cwd=root, check=True)


def main():
    try:
        if len(sys.argv) != 2:
            raise ValueError("Expected one stable release tag")
        print("Updating DBD Tracker / Обновление DBD Tracker...", flush=True)
        update(ROOT, sys.argv[1])
        print("Update completed / Обновление завершено.", flush=True)
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        subprocess.Popen([str(pythonw if pythonw.is_file() else sys.executable), str(ROOT/"tracker.py")],
                         cwd=ROOT)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print("Update failed / Обновление не выполнено:", exc)
        if isinstance(exc, subprocess.CalledProcessError) and exc.stderr:
            print(exc.stderr)
        if sys.stdin.isatty():
            input("Press Enter / Нажмите Enter...")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
