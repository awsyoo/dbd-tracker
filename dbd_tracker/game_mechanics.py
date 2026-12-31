"""Versioned effect assumptions used by the HUD countdown.

The purple countdown is a potential perk window, not evidence that the player
owns a perk. Values are carried forward from the existing game-mechanics
configuration; change the revision when they are verified against a patch.
"""
MECHANICS_REVISION = 1
EFFECT_SECONDS = {"potential_will_to_live": 60, "unhook_endurance": 10}
TERMINAL_STATES = frozenset(("dead", "escaped", "sacrificed", "disconnected"))
