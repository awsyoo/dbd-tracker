# HUD timers

The module is disabled by default. It estimates the possible 60-second Will to Live (Decisive Strike, tier III) and 10-second base Endurance intervals. With Endurance enabled, recovery from dying to injured also estimates up to 10 seconds by default (can be turned off separately). It cannot identify a player's perks, perk tier, hidden effects, or early cancellation through all game actions. It provides no "safe to hit/pick up" guarantee. Behaviour Interactive has not approved this overlay; its use may be restricted by the [game rules](https://support.deadbydaylight.com/hc/en-us/articles/45521322753428-Game-Bans).

## Setup

1. Open **Calibration → Match HUD**. Capture the game after three seconds or import a client screenshot and align all four portraits and objectives. One template applies to both roles.
2. Check crop previews and save the template. Recalibrate if the resolution, HUD scale or layout changes.
3. Open **Overlays → Timers**. Enable the desired countdowns, preview with buttons 1–4 and adjust size, opacity and timing offset.
4. Read the [calibration guide](calibration.md). Missing HUD calibration disables timer recognition.

The purple ring around the portrait estimates Will to Live; the small round badge at bottom right shows seconds. The yellow shield ring to the left estimates Endurance with its own seconds. Both rings pulse gently during the last three seconds and fade in density over about 200 ms on natural expiry. Cancellation hides immediately. The geometry scales with the calibrated portrait and avoids the central recognition crop, including at the screen edge.

The module watches a small portrait region while DBD is foreground (default cap 6.7 captures/s, adjustable in Settings → Performance). It requires three consecutive confident states before displaying a timer. The deadline is estimated from the capture timestamps of the last hooked and first released portrait, not the later confirmation or GUI processing time. A signed correction allows calibration against actual in-game effects; no server timing is known. A confirmed dying-to-injured transition starts only Endurance using the same capture-timestamp estimate; carrying, terminal states and a confirmed healthy state interrupt recovery detection. The tracker cannot know whether another survivor performed the recovery, had We're Gonna Live Forever equipped, its tier, or whether the perk was on cooldown. The timer therefore estimates the maximum possible duration (6/8/10 seconds depending on tier). No additional captures or enabled timeline recording are needed. It conservatively ignores unknown transitions. Carried, hooked again or dead cancel active timers; downed cancels the Endurance timer. F10 hides the overlays; F9 clears the match's timers. Alt-tabbing hides the overlay; after a longer focus loss the module requires a new confirmed hook or downed state. No game memory, input simulation, game files or networking are involved.

Accuracy may be reduced by HUD scaling, killer-specific modifiers, unusual modes, animations and different portraits. The built-in references cover hooked, downed, carried, terminal states and normal/injured portraits; other unrecognized symbols are treated conservatively rather than triggering an unhook. No original game images are bundled. Countdowns are estimates, not confirmed game effects. Try a custom match for the initial calibration.

## Hook stage countdown

Enable **Hook stage timer** independently of Endurance, Will to Live and timeline recording. The same HUD calibration is used; the guide highlights the sacrifice bar if a hooked portrait is recognized. The compact label to the right of the native sacrifice bar shows approximate seconds until the next stage or sacrifice; the native HUD already shows the hook stage. The base duration of each stage is 70 seconds. The bar is split into two halves: the countdown uses only the remaining fraction in the current stage. It never blindly starts a 70-second timer when a hook appears.

A short rolling window (roughly 5–12 seconds depending on physical bar width) estimates the drain rate from visible progress, rejects discontinuities and accommodates slower drain. If the bar stops changing for several seconds, the amber label shows ‖ and the remaining **normal-speed** seconds, not a prediction of when the pause will end. It resumes measuring when the bar moves again. Failed skill checks or a new stage reset the rate estimate. When a frame is ambiguous or HUD is hidden, the badge disappears and is reacquired from visible data. Quantization, contrast, game animations and HUD scale limit precision; this is not a guaranteed game countdown. No extra screenshots or timeline recording are required. The preview has a separate Hook mode.

## Reference

- [Hook stages](https://deadbydaylight.wiki.gg/wiki/Hook_Stages), life-bar fractions and base durations.
- [Reassurance](https://deadbydaylight.wiki.gg/wiki/Reassurance), pauses the sacrifice process.
- [Status HUD](https://deadbydaylight.wiki.gg/wiki/Status_HUD), visible status transitions.
- [We're Gonna Live Forever](https://deadbydaylight.wiki.gg/wiki/We%27re_Gonna_Live_Forever), recovery protection.
- [Will to Live](https://deadbydaylight.wiki.gg/wiki/Will_to_Live), perk duration and cancellation.
- [10.1.0 patch notes](https://forums.bhvr.com/dead-by-daylight/kb/articles/556-10-1-0-chorus-of-sin), base protection duration.
