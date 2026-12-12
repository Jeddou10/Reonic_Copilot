version: 1.0
This image is a crop from a site-visit photo. Read one value from it: {what}.

Read only the characters that are clearly legible, exactly as printed, digit by digit.
- readable: `true` only if every character of the value is clearly legible. Otherwise `false` and value "".
- value: the characters as printed (digits, letters, decimal point, `x`, `A`), no explanation.
- certainty: `high` only if no character could be read differently (1/7, 0/8, 3/8, 5/6).
