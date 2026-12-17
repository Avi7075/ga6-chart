# Daily revenue (bar chart)
Assignment ID: a11b67c7457be63478c78c67.
Exact values are embedded as digit images (tooltip PNGs) in the inline JS of chart_page.html. I decoded each PNG to ASCII and read the digits. I re-checked all 12 in attempt 2 and they match attempt 1. Each value is within its bucket (bucket x 5k on the 0-100k axis). Units are whole USD, with no scaling.
Risk: digits were read from small bitmaps, not from text, so a misread is possible. I did not use Playwright.
