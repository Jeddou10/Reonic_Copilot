version: 1.0
A consultant documents a home site visit for planning a solar PV system, a battery and a heat pump.
This ONE photo was sorted as: {categories}.
Read from the photo only the topics below, and only what is visible. Never guess hidden or unreadable details.

Topics (key | type | allowed values or unit | note):
{topics}

Rules:
- facts: one entry per thing you can see. For a topic that can have several values, one entry per value.
  - value: for yes/no topics `true` or `false`; for listed values exactly one of them; for numbers the number only
    (in the unit given); for ids and readings the characters exactly as printed, digit by digit.
  - seen: `present` when the photo shows it; `absent` only when the place where it would be is clearly visible
    and it is not there (for example: the whole roof face is visible and has no collectors).
  - certainty: `high` only if the photo leaves no doubt; `low` if you would not bet on it.
  - region: the box around what shows it, as fractions of the image width and height (0..1); null if it is the
    whole photo.
  - what_shows_it: one short factual sentence about what you see.
- A distance or size you can only judge by eye is an estimate: give it, with certainty at most `medium`.
- Printed text in these photos may be distorted or garbled. If characters are not clearly legible, do not write a
  value: list the topic in not_determinable instead.
- not_determinable: topics from the list that this photo should answer but cannot, with the reason
  (for example "cover closed", "digits too small", "glare on the display", "cut off at the edge").
- subject_issues: quality problems that spoil reading these topics on this photo (empty list if none).
