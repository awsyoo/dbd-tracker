# Built-in perk signatures

Source: NightLight Default Icons 10.3.1 (locally supplied archive); name catalog:
DBD Toolbox 10.3.2b (2026-12-19). The legacy database contains 256-bit similarity hashes. The two expanded gzip
models contain 512-bit recognition hashes of multiple simulated sizes and offsets,
using normalized shape and fixed-frame features. Neither contains original images
or pixel vectors.
Raw labels for alternate artwork are retained for model compatibility. Verified DLC rename pairs are combined before scoring and export; unrelated competing candidates still require sufficient confidence. See [rename sources](../docs/perk-renames.md).
The downloaded ZIP and all PNG files remain outside this repository.

To update after a patch, obtain the **full** Default Icons archive (not just
the patch delta), update the name catalog and verified filename aliases as
needed, then run:

```sh
python scripts/build_perk_signatures.py path/to/default-icons.zip
python scripts/build_perk_models.py path/to/default-icons.zip
python -m unittest discover -s tests -v
```

The generator refuses incomplete coverage and does not extract the archive.
Test recognition against current scoreboard captures before publishing.
