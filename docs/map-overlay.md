# Clock callout overlay (experimental)

A separate, optional local module. It is disabled by default and does not modify match history, Google Sheets, game memory, game input or game files. Use the in-game windowed fullscreen mode; exclusive fullscreen may not display an ordinary desktop overlay. Behaviour Interactive has not approved this module, so no guarantee against warnings or bans can be made.

## Classic images
The artwork belongs to the artists credited on [Hens Callouts](https://hens333.com/callouts/) (Lethia and diesermerlin). This repository and releases do **not** contain the artwork. Ask the rights holders for permission before use or redistribution. If permitted, click **Download Classic** in **Overlays** (Ctrl+7) to import the missing public Classic images directly from Hens onto your own PC. This is an explicit, one-time action; existing files are skipped, and the downloader does not bypass access restrictions. If the site changes or denies access, manual import remains available: save an image from the source and choose Import map. A folder of local images named after the English or Russian map names (e.g. `Coal Tower.png`, `Badham Preschool II - Classic.png`) can be imported at once. Unknown/duplicate filenames are reported; do not mix Classic with other styles. The catalog contains the 45 current maps listed by Hens and 13 older variations. Use the old variations switch to see the latter.

Imports are saved only under the application's local data directory, `data/overlays/maps/`. Settings are in `data/overlays/settings.json`. Existing SQLite and synchronization schemas are not touched. Keep a copy of the images if migrating to a different PC.

## Use
1. Download or import images, select an image and test the overlay for eight seconds.
2. Set position by dragging the map within the screen-placement preview. Set its width and opacity; choose the game display or the first other monitor.
3. Enable the overlay explicitly. Automatic detection reads small screen regions only while the verified DBD game window is foreground and the tracker is not busy. Two consistent OCR observations are required. It does not save the screenshots or transmit them.
4. English game text is the default using the existing RapidOCR engine. The Russian catalog works in the UI/manual selection; Russian OCR uses a compatible local recognizer at `data/overlays/models/cyrillic.onnx`. Enabling the Twitch lobby scanner downloads the pinned RapidOCR Cyrillic model in the background if it is missing, verifies SHA-256 and uses the embedded dictionary (legacy custom models may also use `cyrillic.txt`). No screenshots or nicknames are sent to the model host. If a model is unavailable or detection is uncertain, use manual selection.
5. The actual overlay is click-through on Windows; F10 temporarily hides/resumes it. F9 clears the map overlay before the normal scoreboard capture. Auto mode also tries to recognize the visible endgame Continue button. If automatic detection is missed, choose the map manually. Manual selection never locks out automatic detection: two agreeing observations of the next map replace it. The program samples the map banner every 0.8 seconds while searching (1.25 seconds after confirmation), and samples the end area at most once per 2.5 seconds.
6. Switch off the overlay whenever not needed.

The OCR timing and crop locations are initial heuristics. Real game banner screenshots across display resolutions, language settings and HUD scales are necessary to validate them. Do not treat a missing or ambiguous map as a confirmed match. Manual selection is the fallback.

## Attribution and permission
- [Hens Callouts](https://hens333.com/callouts/): names of maps and old variants; artwork by Lethia and diesermerlin. No artwork bundled; ask both rights holders (via Hens) for explicit distribution permission, including releases and future updates.
- [DBD Map Overlay](https://github.com/LucaFontanot/dbd-map-overlay): names and multilingual OCR approach used as research reference; program licensed Apache-2.0. No source code or artwork copied.
- [Microsoft layered windows](https://learn.microsoft.com/en-us/windows/win32/winmsg/window-features): native click-through overlay technique.
- [BHVR game bans policy](https://support.deadbydaylight.com/hc/en-us/articles/45521322753428-Game-Bans): third-party tools that give unfair advantages are prohibited; desktop-only design does not constitute official approval.
