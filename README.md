# Daily revenue chart
Canvas line chart with 12 dates (D01-D12). Exact values are in the page source: each point carries a base64 PNG
image of the exact dollar digits (shown in the tooltip). I decoded the images and read the digits visually.
Values are whole USD (no unit scaling). Sanity check against the coarse `bucket` field (bucket*5000) matched every
point within a few thousand dollars. No pixel estimation of the chart was used. Only risk: manual digit reading.
