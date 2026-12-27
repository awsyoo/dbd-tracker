"""Regenerate the public similarity hashes from a locally supplied icon ZIP.

Reads only perk PNG entries; no images, archive contents, or local tracker data
are copied to the repository. The generated TSV contains role, name and hash.
"""
import argparse
import io
from pathlib import Path, PurePosixPath
import sys
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PIL import Image
from dbd_tracker.tracker import PERK_NAMES, PERK_SHARED_NAMES, perk_icon_name, reference_feature, perk_signature


def build(source, output):
    signatures = set()
    unmapped = []
    with zipfile.ZipFile(source) as archive:
        for entry in archive.infolist():
            path = PurePosixPath(entry.filename.replace("\\", "/"))
            if entry.is_dir() or path.suffix.lower() != ".png" or "perks" not in [p.lower() for p in path.parts]:
                continue
            if entry.file_size > 4_000_000:
                continue
            role_name = perk_icon_name(str(path))
            if not role_name:
                unmapped.append(str(path))
                continue
            with Image.open(io.BytesIO(archive.read(entry))) as img:
                if max(img.size) > 2048:
                    continue
                signature = perk_signature(reference_feature(img))
            if signature is None:
                continue
            role, name = role_name
            signatures.add((role, name, signature.tobytes().hex()))
            shared = PERK_SHARED_NAMES.get((role, name))
            if shared:
                signatures.add((role, shared, signature.tobytes().hex()))
    if not signatures:
        raise ValueError("No valid perk icons found in the archive")
    coverage = {(r, n) for r, n, _ in signatures}
    missing = [(r, n) for r, names in PERK_NAMES.items() for n in names if (r, n) not in coverage]
    print(f"{len(coverage)}/{sum(map(len, PERK_NAMES.values()))} names; {len(signatures)} signatures")
    print("Unmapped icon files:", len(unmapped))
    for role, name in missing:
        print(f"Missing: {role}: {name}")
    if missing:
        raise ValueError("Incomplete archive: existing built-in database was not replaced")
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = output.with_suffix(".tmp")
    temp.write_text("# simhash-rademacher-256-v1\n" + "\n".join(
        "\t".join(row) for row in sorted(signatures)) + "\n", encoding="utf-8", newline="\n")
    temp.replace(output)
    return coverage, unmapped


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parents[1] / "assets" / "perk-signatures.tsv")
    args = parser.parse_args()
    build(args.archive, args.output)
