# Development

For normal installation, use the Windows installer from [Releases](https://github.com/awsyoo/dbd-tracker/releases/latest). See the [user guide](user-guide.md) or [Russian user guide](user-guide.ru.md).

## Run from source on Windows

1. Install [Python 3.12 x64](https://www.python.org/downloads/) and [Git for Windows](https://git-scm.com/download/win).
2. Clone the repository and run `install.bat`, then `start.bat`.
3. To update a clean source checkout, close the app and run `update.bat`. Use `start-debug.bat` for startup errors.

Local user data, credentials, recordings and imported images must never be committed. See [Security](../SECURITY.md).

## Test, build and release

Run the tests from the root:

```sh
python -m unittest discover -s tests -v
```

For packaging, follow the [installer guide](windows-installer.md). The Windows workflow tests the installer and publishes versioned releases from main after successful validation. The [website guide](../website/README.md) explains the static build and browser audit.

When changing the application version, add matching `## X.Y.Z` headings with substantive user-facing changes to [CHANGELOG.en.md](../CHANGELOG.en.md) and [CHANGELOG.md](../CHANGELOG.md). English release notes are listed first, Russian second. The script validates both sections and generates the Release body without network translation or AI:

```sh
python scripts/release_notes.py --version 0.9.36 --output release-notes.md
```

Never reuse a released version for modified installer binaries. Existing releases are not overwritten; only empty or legacy auto-generated changelog-only descriptions may be enriched.

## Source layout

- `dbd_tracker/`: desktop application, OCR, analytics and optional overlays.
- `assets/`: branding and numerical recognition references.
- `scripts/`: updates, migration, maintenance and release tools.
- `installer/`: Windows packaging and smoke tests.
- `tests/`: automated tests and fixtures.
- `docs/`: user and developer documentation.
- `website/`: bilingual GitHub Pages site.

The root `tracker.py` and BAT files remain supported compatibility entry points. See [quality validation](quality-validation.md) for native and real-game tests and [material rights review](release-readiness.md) for licensing and game-policy constraints.

## Publish catalog metadata independently

Edit `assets/catalog.json` on top of the latest published revision. Verify official English and Russian titles against current game metadata, update `game_patch`, then increment the integer `revision`. Add names to the corresponding role, Russian names to `perk_ru`, canonical characters and costume aliases to `characters`, and verified historical title pairs to `renames`. Keep existing titles, aliases and rename pairs; do not change existing identities or reuse a revision. Schema 1 is additive; incompatible corrections require a new supported schema/application release. Run `python -m unittest discover -s tests -p test_catalog_updates.py -v` and the full test suite before merging. Once merged into main, existing clients can download the JSON directly without a new application release; do not bump the app version for metadata-only changes. The bundled legacy names and signatures are the compatibility floor, not a source of new icon recognition models. Do not include game artwork, private data or executable code.
