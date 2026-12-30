"""Generate update metadata from the exact official installer before publication."""
import hashlib
import json
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.update_app import MANIFEST_NAME, version_tuple
from scripts.windows_update import RELEASES, MAX_INSTALLER_BYTES


def write_manifest(installer, tag):
    version_tuple(tag)
    installer = Path(installer)
    expected = f"DBD-Tracker-{tag[1:]}-Windows-x64-Setup.exe"
    size = installer.stat().st_size
    if not tag.startswith("v") or installer.name != expected or not 0 < size <= MAX_INSTALLER_BYTES:
        raise ValueError("Invalid installer")
    with installer.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    manifest = installer.parent / MANIFEST_NAME
    manifest.write_text(json.dumps({"tag_name": tag, "draft": False, "prerelease": False,
        "assets": [{"name": expected, "browser_download_url": f"{RELEASES}/{tag}/{expected}",
                    "size": size, "digest": "sha256:" + digest}]}), encoding="utf-8")
    return manifest


if __name__ == "__main__":
    write_manifest(sys.argv[1], sys.argv[2])
