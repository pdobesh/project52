# Deviations from the analysis plan of Brief 18

This table is outside the hashed plan, so a new row does not change `plan_sha256`. Rows are only added,
never removed or rewritten.

- **The plan changes:** `analysis-plan-v1.yaml` stays as it is. A complete `analysis-plan-v2.yaml` gets
  its own hash, a row here and the tag `plan-b18-v2`, before the next live call or use of labels.
- **The plan stays, but a step went another way** (a missing sample, a used-up holdout read, a live alarm
  position that differs): only a row here.
- Finished result lines keep the hash they were measured under. A live run cannot go on under another hash.
- Differences from the brief are not deviations from the plan. They are in `DECISIONS.md`.

| No. | Date (UTC) | Plan field | Planned | Done | Why | What was already seen (labels, live answers, holdout) | Suites affected | plan_sha256 before | plan_sha256 after | Approved by |
|---|---|---|---|---|---|---|---|---|---|---|
