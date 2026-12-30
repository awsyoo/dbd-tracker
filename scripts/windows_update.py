"""Verified installer updates for the standalone Windows distribution."""
from dataclasses import dataclass
import hashlib
from pathlib import Path
import re
import shutil
import tempfile

from scripts.update_app import RELEASE_API, MANIFEST_NAME, UpdateRateLimited, fallback_tag, version_tuple

RELEASES = "https://github.com/awsyoo/dbd-tracker/releases/download"
MAX_INSTALLER_BYTES = 1024 * 1024 * 1024


@dataclass(frozen=True)
class InstallerRelease:
    tag: str
    url: str
    digest: str
    size: int
    name: str


def latest_installer(current, get=None):
    if get is None:
        import requests
        get = requests.get
    response = get(RELEASE_API, timeout=10, headers={"Accept": "application/vnd.github+json"})
    if response.status_code in (403, 429):
        tag = fallback_tag(get)
        if version_tuple(tag) <= version_tuple(current):
            return None
        response = get(f"{RELEASES}/{tag}/{MANIFEST_NAME}", timeout=10)
        if response.status_code != 200:
            raise UpdateRateLimited("GitHub API limit; verified installer metadata unavailable. Open the Releases page.")
        try:
            release = response.json()
            if release.get("tag_name") != tag:
                raise ValueError("Release tag mismatch")
            installer = verified_release(current, release)
            if installer is None:
                raise ValueError("Missing installer")
            return installer
        except (ValueError, TypeError, AttributeError) as exc:
            raise UpdateRateLimited("GitHub API limit; invalid installer metadata. Open the Releases page.") from exc
    if response.status_code == 404:
        return None
    response.raise_for_status()
    return verified_release(current, response.json())


def verified_release(current, release):
    tag = release.get("tag_name", "")
    if release.get("draft") or release.get("prerelease") or not tag.startswith("v"):
        return None
    if version_tuple(tag) <= version_tuple(current):
        return None
    name = f"DBD-Tracker-{tag[1:]}-Windows-x64-Setup.exe"
    url = f"{RELEASES}/{tag}/{name}"
    for asset in release.get("assets", []):
        if asset.get("name") != name or asset.get("browser_download_url") != url:
            continue
        digest = asset.get("digest") or ""
        size = asset.get("size")
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest) or type(size) is not int or not 0 < size <= MAX_INSTALLER_BYTES:
            raise ValueError("Installer integrity metadata missing or invalid.")
        return InstallerRelease(tag, url, digest[7:], size, name)
    # A source-only release is not an update for an installed executable.
    return None


def download_installer(release, get=None, *, temp_root=None):
    if get is None:
        import requests
        get = requests.get
    directory = Path(tempfile.mkdtemp(prefix="dbd-update-", dir=temp_root))
    path = directory / release.name
    try:
        # Never accept a path or URL from a user-controlled field.
        expected = f"DBD-Tracker-{release.tag[1:]}-Windows-x64-Setup.exe"
        version_tuple(release.tag)
        if not release.tag.startswith("v") or release.name != expected or release.url != f"{RELEASES}/{release.tag}/{expected}":
            raise ValueError("Invalid installer identity.")
        if not 0 < release.size <= MAX_INSTALLER_BYTES or not re.fullmatch(r"[0-9a-f]{64}", release.digest):
            raise ValueError("Invalid installer integrity metadata.")
        count = 0
        digest = hashlib.sha256()
        with get(release.url, timeout=(10, 30), stream=True) as response:
            response.raise_for_status()
            with path.open("xb") as file:
                for chunk in response.iter_content(1024 * 1024):
                    if not chunk:
                        continue
                    count += len(chunk)
                    if count > release.size:
                        raise ValueError("Installer exceeds expected size.")
                    digest.update(chunk)
                    file.write(chunk)
        if count != release.size or digest.hexdigest() != release.digest:
            raise ValueError("Installer checksum or size mismatch.")
        return path
    except BaseException:
        shutil.rmtree(directory, ignore_errors=True)
        raise
