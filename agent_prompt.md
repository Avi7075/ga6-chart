# Task: extract exact revenue values from an interactive chart

You are an unattended agent. Work in the current directory. The chart window is only open for a short time, so be quick and careful.

## Files already captured for you (in this directory)
- `chart_url.txt` – URL of the chart. It contains a private signed token. Use it only to open the page. NEVER copy it or any part of it into any output file.
- `chart_page.html`, `chart_text.txt`, `chart.png` – the rendered chart page.
- `net/` – every JSON/JS/text response the page loaded. The data is often embedded in one of these, or in inline JS in `chart_page.html`.

## Goal
Find the chart's **assignment ID** (shown on the chart) and the **revenue for every date code** (D01, D02, ...), as whole-dollar integers.

Prefer, in order:
1. Exact data found in `net/` or in the page source (best: exact).
2. Reading values programmatically from the live page with Playwright (e.g. read chart-library state, tooltips on hover, DOM/SVG attributes, canvas data via the library API).
3. Only if nothing else works, estimate from `chart.png` pixels – and say so in README.md.

Watch for traps: units like "thousands"/"millions" (convert to whole dollars), axis offsets, log scales, truncated axes, duplicate or decoy series, and date labels that must be mapped to codes D01.. exactly as the page defines them. Every date must be present; missing or wrong dates score zero.

## Write these three files in the current directory
1. `report.json` exactly in this shape (no other keys needed):
   `{"assignment":"<ID shown on chart>","values":{"D01":12345,"D02":67890}}`
   Values must be integers.
2. `extract.txt` – the extraction script or reproducible step-by-step agent instructions (e.g. which file/field the data came from, the code you ran). It must not contain the chart URL, any `quizSign`/token, or any email address.
3. `README.md` – short: what the chart was, how values were obtained, any assumptions or uncertainty.

## Hard rules
- Never write sign-in links, tokens, `quizSign`, query strings from the chart URL, or student emails into any output file.
- Do not push to GitHub or submit anything; the watcher does that after you finish.
- Finish by printing `DONE`.
