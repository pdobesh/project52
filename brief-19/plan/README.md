# Analysis plan of Brief 19: status

**Status: draft.** `analysis-plan-v1.yaml` still has `TO_FILL` fields. The tag `plan-b19-v1` does not
exist. `control_b` and `drift` may not be scored; `b19_score.planfile.require_tag` refuses them.
`stream-v1` is frozen (generator commit `38fdf17`, 2,180,000 tasks, two builds byte-identical, hashes in
`../fixtures/labsim/v1/stream-v1/manifest.json`). The model, the reference summary and the thresholds are
not recorded in the plan yet, and there is no `thresholds-v1.json` here. The owner's decisions A to C of
`PLAN.md` can still change the plan until the tag.
The status is kept here, outside the hashed plan.

Run from `brief-19/` in WSL:

```bash
PYTHONPATH=. ~/.venvs/project52/bin/python -m b19_score.planfile check    # unfilled fields, mismatches
PYTHONPATH=. ~/.venvs/project52/bin/python -m b19_score.planfile sha256   # plan_sha256
```

## Form of the plan file

The file is kept in canonical form, so the SHA-256 of its bytes is `plan_sha256`; it holds no comments.
After an edit run `python -m b19_score.planfile format`. What the comments would say:

- `thresholds_sha256` is also the `config_hash` of every result row.
- `correct_channels` is judged for `data-drift` and the baselines only. `manifest_channel` is `channel` of the
  injection manifest. For `broken_feature`, `zero_or_missing` counts only with `detail_feature` equal to
  `manifest_channel` (decision A in `PLAN.md`, default until the tag; random level 2 of 12); the strict count
  of `manifest_channel` alone is printed beside. An empty list means the type is not judged.
- Window: processed batches onset to onset + horizon - 1. An accuracy alarm of rank 1 to 3 rests on data
  before the onset and is false. An alarm before the onset is false, is reported apart and neither cancels nor
  replaces a detection. A detector resets after an alarm and is not touched at the onset.

## Steps before the tag

1. Freeze `stream-v1` (done), build the model, the reference summary and the thresholds (not done).
2. Fill every `TO_FILL` field. `check` reports nothing.
3. The security gate passes; commit, merge into `main`, CI green (the owner decides about the push).
4. The owner reads the budget, the horizon, the matrix, `correct_channels` and the rule for accuracy
   alarms of rank 1 to 3; `error_after_concept_swap` is at least 0.34.
5. Nobody has scored `control_b` or `drift` and no drill has run. The local Git e-mail is the GitHub
   noreply address (check it without printing it): an annotated tag publishes it.
6. Owner only: an annotated tag `plan-b19-v1` whose message holds `plan_sha256=<64 hex>`, then its push.
7. Then `plan-tag-v1.json` is written (`schema`, `tag`, `tag_object`, `commit`, `plan_sha256`,
   `tagged_at`).

## Not built yet

The check of the tag in `ci/offline.sh` (tag missing while results exist, moved tag, rows older than the
tag). `require_tag` guards a local scoring run only.
