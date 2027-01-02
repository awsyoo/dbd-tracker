# Desktop interface design

The desktop UI uses the existing project banner, graphite surfaces, high-contrast light text and a restrained violet accent. It is organized around the real task: press F9, review the five players and save. The six core sections stay in a single workspace with persistent filters; settings and match review use separate dialogs. Secondary actions are available through a searchable command menu (Ctrl+K). The sidebar carries the project’s own logo and original line icons. A graphite palette and violet selection distinguish the app from its references.

The 0.5.0 update takes navigation hierarchy and visual restraint from [Linear](https://linear.app/), and keyboard-first action discovery from [Raycast](https://www.raycast.com/). It does not replicate either interface. See [competitor analysis and priorities](design-and-roadmap.md).

- Flat player rows with separators; four equal perk columns; the killer row is visually distinct.
- Strong text contrast, semantic text and symbols in addition to warning colors.
- Readable Segoe UI, consistent spacing, native Windows window controls.
- Resizable match review, scrolling for small displays, fixed save and cancel actions, keyboard search and navigation.
- One shared palette in `dbd_tracker/desktop_theme.py`; no extra installed UI framework.

The contrast test targets WCAG AA (4.5:1 for normal text) for primary palette pairs. OS dialogs can remain system-themed. Dark title bars are applied only if supported.

References:
- [NN/g: AI Prototyping in Real Design Contexts](https://www.nngroup.com/articles/ai-prototyping/)
- [NN/g: Prompt to Design Interfaces](https://www.nngroup.com/articles/vague-prototyping/)
- [Microsoft: Color in Windows](https://learn.microsoft.com/en-us/windows/apps/design/style/color)
- [Microsoft: Accessible text requirements](https://learn.microsoft.com/en-us/windows/uwp/design/accessibility/accessible-text-requirements)
- [Microsoft: Support Dark and Light themes in Win32 apps](https://learn.microsoft.com/windows/apps/desktop/modernize/apply-windows-themes)

## 0.20: shared presentation tokens

Graphite background `#101114`, surface `#16171B`, field `#1D1F25`, hover `#292C34`, border `#343740`, text `#EDEEF2`, muted `#9CA3AF`, accent `#9B87F5`. Red indicates danger, green success, amber uncertainty and blue information. Navigation motion is short and non-blocking; the app respects the Windows motion preference and the interface animation setting.

## Motion tokens (0.20.3)

Button hover 120 ms, embedded panel feedback 160 ms, section and tab transitions 200 ms. Ease-out curves, frame updates bounded by elapsed time, cancellable on input or navigation. Pages are shown immediately; title tint, a fixed-size accent line and navigation marker animate without moving or hiding the content. Native button states, window opacity, geometry and keyboard behavior remain unchanged. Reduced motion disables effects, without delaying any interaction. No animation loop while idle, and no changes to the capture or overlay pipelines.
