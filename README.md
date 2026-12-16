# Daily revenue chart
Line chart, 12 points (D01-D12), assignment ID 6cbeca039c71ea8cf40c34a7.
The exact revenue is not text anywhere; each point in the inline script carries a base64 PNG showing the value in digits (the tooltip image). I decoded the 12 images and read the digits by eye (no OCR). Values are whole USD, no unit scaling.
Sanity check: every value matches its point's `bucket` field x 5000 within rounding. Remaining risk: a misread digit.
