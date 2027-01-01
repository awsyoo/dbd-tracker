# Strict calibration 0.18 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans or superpowers:subagent-driven-development. Steps use checkbox syntax.

**Goal:** Restrict live recognition to user-approved window-local regions; remove hook-stage, hook time and deep-wound features.
**Architecture:** A versioned calibration store keyed by exact capture size supplies immutable pixel regions to existing capture and recognition controllers. The Qt calibration page is the primary path, with deterministic repeated scoreboard row geometry approved before use.
**Tech Stack:** Python, Pillow, RapidOCR, PySide6, existing shared capture service and SQLite.
**Spec:** User-approved 0.18 discussion; one HUD geometry across roles, four lobby name zones per role, no automatic fallback, no user portrait exemplars, independently disabled unconfigured features.

## Global Constraints
- No unapproved crop, searching for scale or expanding the search rectangle in live production.
- Calibrate/export/import only window-local exact pixel boxes; no implicit scaling across resolutions.
- No game memory, injections, simulated input, or F9 reassignment.
- Preserve historical records and existing uncommitted 0.17.16 fixes.

## Review Focus
- Missing/malformed/other-size calibration: no scan, safe status.
- Scoreboard title missing or wrong: no recognition or save.
- Different per-role nickname regions: no cross-role lookup; no anonymous or own lookup.
- HUD injury/unknown/terminal transitions: no new false timer events.
- Calibration changes while workers run: reject stale observations; maintain old durable data.

## Tasks
- [ ] CalibrationStore: validated versioned data, exact size and fields; independent region saving, repeated-row preview/approval, import/export, tests.
- [ ] HUD and timeline: strict portrait profile, fixed additional ROIs, remove hook-stage and deep-wound detection, test state transitions.
- [ ] Lobby: independently calibrated controls and four nickname slots per role; test absence of unconfigured/other-role scans.
- [ ] Scoreboard: calibrated title and five row fields, strict Reader, no geometry fallback, test custom alignments and missing calibration.
- [ ] Phase/map/runtime: use strict calibration; honor capture rate, stop intro after 15 seconds of match, TAB only from calibrated zone; shared controller wiring.
- [ ] Qt calibration page: capture via delayed screenshot or hotkey, explicit rectangle confirmation, field validation and review; retire legacy launch path with supported Qt dependency.
- [ ] Verification: run regression suite, review diff, update docs/version, publish through existing GitHub release workflow if access permits.
