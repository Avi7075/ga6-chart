# Daily revenue chart (line, 12 points D01-D12)
The page stores no numeric revenue; each point carries a small PNG showing the exact whole-dollar value (USD, no unit scaling).
I decoded the 12 PNGs from the inline JS in chart_page.html and read the digits visually (no OCR available).
Sanity check: every value is within ~3k of its coarse `bucket`*5000, which catches gross misreads only.
Uncertainty: a single misread digit is possible. Playwright was not used.
