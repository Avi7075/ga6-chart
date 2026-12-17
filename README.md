# Daily revenue bar chart
Chart: bar chart, 12 dates (D01-D12) over two weeks. Exact revenue is embedded in the page as
digit images (tooltip bitmaps) in the inline JS data; I decoded them and read the digits visually.
Each value was cross-checked against the point's coarse `bucket` (value/5000 rounded) - all 12 agree.
Units are whole USD; no scaling needed. Uncertainty: digits were read by eye from small bitmaps,
so a misread of a digit that does not change the bucket is possible; the live page was not opened.
