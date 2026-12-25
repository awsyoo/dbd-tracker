# Desktop interface design

The desktop UI uses the existing project banner, graphite surfaces, warm off-white text and a restrained red accent. It is organized around the real task: press F9, review the five players and save. Settings, updates and exports stay in the secondary toolbar rather than becoming dashboard cards.

- Flat player rows with separators; four equal perk columns; the killer row is visually distinct.
- Strong text contrast, semantic text and symbols in addition to warning colors.
- Readable Segoe UI, consistent spacing, native Windows window controls.
- Resizable match review, scrolling for small displays, fixed save and cancel actions, keyboard search and navigation.
- One shared palette in `desktop_theme.py`; no extra installed UI framework.

The contrast test targets WCAG AA (4.5:1 for normal text) for primary palette pairs. OS dialogs can remain system-themed. Dark title bars are applied only if supported.

References:
- [NN/g: AI Prototyping in Real Design Contexts](https://www.nngroup.com/articles/ai-prototyping/)
- [NN/g: Prompt to Design Interfaces](https://www.nngroup.com/articles/vague-prototyping/)
- [Microsoft: Color in Windows](https://learn.microsoft.com/en-us/windows/apps/design/style/color)
- [Microsoft: Accessible text requirements](https://learn.microsoft.com/en-us/windows/uwp/design/accessibility/accessible-text-requirements)
- [Microsoft: Support Dark and Light themes in Win32 apps](https://learn.microsoft.com/windows/apps/desktop/modernize/apply-windows-themes)
