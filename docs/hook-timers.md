# Unhook timers (experimental)

The module is disabled by default. It estimates the possible 60-second Will to Live (Decisive Strike, tier III) and 10-second base Endurance intervals. It cannot identify a player's perks, perk tier, hidden effects, or early cancellation through all game actions. It provides no "safe to hit/pick up" guarantee. Behaviour Interactive has not approved this overlay; its use may be restricted by the [game rules](https://support.deadbydaylight.com/hc/en-us/articles/45521322753428-Game-Bans).

## Setup

1. Open Overlays → Timers. Select Killer or Survivor for calibration.
2. Click Capture HUD (3s), then switch to a real game window. Alternatively select one of your own full-game screenshots with From file.
3. Move the preset rectangle by dragging its centre; resize from its sides or corners. Align its four circles with the four portrait icons, excluding player names.
4. Review the automatically recognized states under the screenshot and save the placement. No manual status labels or reference screenshots are needed. Built-in coarse numerical gradient signatures are derived from a provided gameplay screenshot; no screenshot, names, or original icon pixels are included.
5. Calibrate the other role if you use both. Automatic profile mode selects an aligned profile on a confirmed hook; if the positions are ambiguous, select the correct profile manually. Recalibrate after changing HUD scale or aspect ratio.
6. Enable either or both timers. Use buttons 1–4 to preview in the application and (if calibrated) on the desktop. Adjust timing offset (default 0 seconds, range -2 to +4), size and opacity. The old default 2-second delay is migrated to zero; other saved offsets are preserved.

The purple ring around the portrait estimates Will to Live; the small round badge at bottom right shows seconds. The yellow shield ring to the left estimates Endurance with its own seconds. Both rings pulse gently during the last three seconds and fade in density over about 200 ms on natural expiry. Cancellation hides immediately. The geometry scales with the calibrated portrait and avoids the central recognition crop, including at the screen edge.

The module watches a small portrait region while DBD is foreground (default cap 6.7 captures/s, adjustable in Settings → Performance). It requires three consecutive confident states before displaying a timer. The deadline is estimated from the capture timestamps of the last hooked and first released portrait, not the later confirmation or GUI processing time. A signed correction allows calibration against actual in-game effects; no server timing is known. It conservatively ignores unknown transitions. Carried, hooked again or dead cancel active timers; downed cancels the Endurance timer. F10 hides the overlays; F9 clears the match's timers. Alt-tabbing hides the overlay; after a longer focus loss the module requires a new confirmed hook. No game memory, input simulation, game files or networking are involved.

Accuracy may be reduced by HUD scaling, killer-specific modifiers, unusual modes, animations and different portraits. The built-in references cover the hooked symbol and normal/injured portraits; other unrecognized symbols are treated conservatively rather than triggering an unhook. No original game images are bundled. The current release must be validated in real matches before relying on its countdowns. Try a custom match for the initial calibration.

## Reference

- [Status HUD](https://deadbydaylight.wiki.gg/wiki/Status_HUD), visible status transitions.
- [Will to Live](https://deadbydaylight.wiki.gg/wiki/Will_to_Live), perk duration and cancellation.
- [10.1.0 patch notes](https://forums.bhvr.com/dead-by-daylight/kb/articles/556-10-1-0-chorus-of-sin), base protection duration.
