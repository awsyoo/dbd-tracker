# Quality validation

Run `python -m unittest discover -s tests -v` from the repository root.

## Recognition regression checks

The scoreboard geometry matrix uses generated diamond grids, no game files or player data. It covers 540p, 720p, 1080p, 1440p and 2160p, HUD scale 70–120%, brightness 18–100% and contrast 60–100% in nine selected combinations. Separate negative tests reject uniform frames. Passing these tests verifies layout detection under controlled transformations, not the accuracy of OCR or very similar perk icons on live gameplay.

## Resource and interface checks

- Bounded capture and scan diagnostic buffers; active Python thread count in the copied diagnostics.
- No periodic refresh of hidden diagnostics or timer-preview pages; no repeated static timer canvas drawing.
- Stop signal releases the Windows hotkey loop without waiting for another keypress.
- Transient map-recognition errors retry after three seconds.
- Destroyed pages release navigation references and delayed callbacks.
- Command palette position stays within the owner's monitor bounds, including negative coordinates.
- Literal one-argument Russian UI translations are checked automatically; dynamic strings still require manual review.

## Windows acceptance (still required)

1. Open Diagnostics, copy a report after two minutes at idle, then after two minutes in a match. Use identical module settings for comparison.
2. Change between overlay tabs and diagnostics repeatedly, switch UI language, and close the application. Verify that no abandoned process remains and F9 can register upon relaunch.
3. Open the command palette on a secondary monitor positioned left of or above the primary monitor. Check scroll and filter interaction.
4. Compare recognition on actual screenshots at different HUD scales, lighting and resolutions. Report misreads and unknowns rather than assuming synthetic tests establish real-game accuracy.

No additional screenshots are required for these automated checks. Native GUI tests require Windows or a supported desktop display; the local headless environment cannot verify actual overlay rendering or Windows CPU/memory changes.
