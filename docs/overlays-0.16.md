# Overlay architecture 0.16

The application now has a single presentation scheduler and per-overlay native
window owners. It reads the immutable game-state snapshot, confirmed portrait
events and the lobby roster. Presentation never requests pixels or OCR jobs.
The legacy recognition controllers remain responsible for sampling the shared
capture service. Their standalone rendering paths are not started in the
managed application; they are retained for existing compatibility tests.

- Map: the displayed manual scheme is independent of the recognized map ID.
  The automatic display retains the confirmed match map, and is hidden during
  loading, results and loss of game focus.
- Timers: each of the four slots tracks an authoritative portrait transition.
  A short unreadable portrait no longer discards a recent confirmed anchor.
  A longer gap, capture restart or changed layout still interrupts continuity.
  The logical timer is not erased by a focus or HUD interruption. A tilde marks
  a potential perk window, not proof of perk ownership.
- Twitch: visible label evidence can establish a lobby when phase OCR is delayed.
  Network requests and display still require a confirmed lobby, and responses
  are scoped to that lobby generation and player's visit. Status expiry is
  independent for each player. Position is always derived from the nickname
  box; historic manual Twitch offsets are retained only for settings
  compatibility and ignored by the renderer. The size preference is retained.
- A separate bounded map-banner OCR lane keeps retained introduction evidence
  independent of the longer lobby/phase OCR tasks. The managed phase reader also accepts a coherent visual gameplay HUD before initiating expensive OCR when the shared scoreboard structure detector has ruled out a candidate. The independent banner reader retains map evidence.
- Window focus and geometry are resolved independently of capture freshness; a short capture stall does not restart the detector workers or hide confirmed presentation. Pixel acquisition remains subject to CaptureAdapter freshness rules.
- F10 hides presentation without cancelling capture or logical countdowns.
  F9 remains the existing manual retained-scoreboard action.

The layout editor contains only the map and the two HUD role profiles. Existing
position, size and opacity settings remain in their current files.
The diagnostics tab reports lifecycle, reason, active elements, frame timing,
errors/recovery and raw HUD acceptance/transition counters.

## Remaining acceptance checks

The synthetic tests exercise state, identity, visibility, failure isolation,
and configuration without native game windows. Windows CI validates the
regressions and installer, but is not a substitute for real-match testing.
For practical acceptance, record a local match in both roles, test an actual
unhook, enter both lobby types, switch focus during an active timer and confirm
the map from the real intro. Compare the raw HUD diagnostics with the journal.
Actual recognition accuracy and the requested eight-hour continuous run
require the user's Windows game environment.
