# Activity heatmap (0.9.10)

Open **My statistics → Activity heatmap** or search for Heatmap in the command menu.

The 7 rows are Monday through Sunday and the 24 columns are local clock hours. Every saved match is placed in one cell using its original scoreboard save timestamp, converted to the system's local timezone at that date (including daylight saving when applicable). This is **not** the start of play or the amount of time spent playing. Re-saving or editing an existing match retains the original timestamp. History with invalid or future timestamps is omitted and counted separately.

Choose the period (all time, 7/30/90 local calendar days, or inclusive custom dates), role and observed character. Character aliases are normalized; labels follow the interface language. Hover or use arrow keys to display exact values and metric-specific sample sizes in the detail panel.

Metrics:
- Match count: every included saved match, regardless of outcome.
- Win rate: escapes as survivor and 3–4 kills as killer, divided by matches with known eligible outcomes. This is a descriptive tracker convention, not an official game result or MMR.
- Average score: known nonnegative bloodpoint scores.
- Escape rate: escapes divided by known survivor escapes/deaths.
- Average kills, kill percentage and 4K rate: only killer matches with all four resolved kill/escape outcomes, excluding disconnects and incomplete results.

Neutral cells mean no observations or no known results; known zero is distinct. Percentage and kill scales are fixed, count and score use the maximum within the filtered heatmap. Performance cells with fewer than five measured matches are muted and dashed. The cutoff is a visual caution, not a claim that five matches establish a reliable effect. No recommendations about optimal hours are generated.

The heatmap reads only the existing match history. No timeline events, screenshot polling, duration estimates, extra database tables, or network requests are needed.
