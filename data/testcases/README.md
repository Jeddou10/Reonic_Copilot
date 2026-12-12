# Test visits

One folder per visit: `data/testcases/<id>/`. Copy `_template/` to start. How to build them: `.claude/skills/build-test-case/SKILL.md`.

```
<id>/
  visit.json      inputs and description
  expected.json   answer key, schema contracts/expected_answers.schema.json
  transcript.json optional: a perturbed or synthetic transcript (else visit.json points to a provided one)
  photos/         optional: our own photos (else visit.json lists provided ones by file name)
```

Ids: `c-` composed, `p-` perturbed, `s-` synthetic, `a-` adversarial, `x-` other checklist, `v-` voice note (a recording run through speech-to-text; kind `voice`). Example: `c-001-becker-roof`.
