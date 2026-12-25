# Unhook timers (experimental)

The module is disabled by default. It estimates the possible 60-second Will to Live (Decisive Strike, tier III) and 10-second base Endurance intervals. It cannot identify a player's perks, perk tier, hidden effects, or early cancellation through all game actions. It provides no "safe to hit/pick up" guarantee. Behaviour Interactive has not approved this overlay; its use may be restricted by the [game rules](https://support.deadbydaylight.com/hc/en-us/articles/45521322753428-Game-Bans).

## Setup

1. Open Overlays → Timers. Select Killer or Survivor for calibration.
2. Click Capture HUD (3s), then switch to a real game window. Alternatively select one of your own full-game screenshots with From file.
3. Drag a single rectangle spanning all four portrait circles, excluding names. The first and last guides should align with the first and fourth icons.
4. Label clearly visible states: free portrait, hooked, downed, carried or dead/out. Leave uncertain rows skipped. Save. At least one hooked reference is required; add examples of all states for best results. Use the same method later to improve references. Only coarse local numerical gradient descriptors and normalized positions are saved, not screenshots or copied icons.
5. Calibrate the other role if you use both. Automatic profile mode selects an aligned profile on a confirmed hook; if the positions are ambiguous, select the correct profile manually. Recalibrate after changing HUD scale or aspect ratio.
6. Enable either or both timers. Use buttons 1–4 to preview in the application and (if calibrated) on the desktop. Adjust delay (default 2 seconds), size and opacity.

The module watches a small portrait region approximately every 150 ms when DBD is foreground. It requires consecutive confident states before starting, and maintains independent deadlines. It conservatively ignores unknown transitions. Carried, hooked again or dead cancel active timers; downed cancels the Endurance timer. F10 hides the overlays; F9 clears the match's timers. Alt-tabbing hides the overlay; after a longer focus loss the module requires a new confirmed hook. No game memory, input simulation, game files or networking are involved.

Accuracy depends on locally supplied examples and may be reduced by HUD scaling, killer-specific modifiers, unusual modes, animations and different portraits. No stock reference icons are bundled. The current release must be validated in real matches before relying on its countdowns. Try a custom match for the initial calibration.

## Reference

- [Status HUD](https://deadbydaylight.wiki.gg/wiki/Status_HUD), visible status transitions.
- [Will to Live](https://deadbydaylight.wiki.gg/wiki/Will_to_Live), perk duration and cancellation.
- [10.1.0 patch notes](https://forums.bhvr.com/dead-by-daylight/kb/articles/556-10-1-0-chorus-of-sin), base protection duration.
