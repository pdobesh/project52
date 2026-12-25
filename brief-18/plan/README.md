# Analysis plan of Brief 18

**Status: draft.** The plan counts only after the owner has tagged the commit on `main` as `plan-b18-v1`.
This status is here and not in the plan, because the plan is hashed.

| File | What it is |
|---|---|
| `analysis-plan-v1.yaml` | the plan: certificate, LLM leg, holdout, audit chart, drill, call cap |
| `plan.sha256` | `plan_sha256` of the plan as committed; a test fails when the two differ |
| `planfile.py` | the hash, the check for unfilled fields and differences to the files |
| `deviations.md` | changes after the tag, outside the hash |

Run from `brief-18/`:

```bash
python -m plan.planfile sha256   # prints plan_sha256
python -m plan.planfile check    # lists what is still missing; the tag waits until the list is empty
python -m plan.planfile write    # rewrites plan.sha256 after a change of the draft
```

Steps before the tag:

1. Brief 16 has frozen `triage-v1` and `triage-llm-v1`: write the SHA-256 of both
   `SHA256SUMS` files and `holdout_labels_sha256` into the plan.
2. Brief 17 has drawn the golden list: write its SHA-256.
3. The owner has approved the prompt and the temperature (`llm.owner_approval`) and the limit of the smoke
   run (`smoke.owner_approval`), and `awaiting_owner` in `evals/llm-config-v1.json` is empty. The plan
   holds the two hashes of the proposal; after a change copy those that `python -m b18_live.request` prints.
4. The owner has approved the replay settings of the drill (`drill.replay`): replace the text in
   `owner_approval` with the date of the approval. Until then `check` lists the field.
5. The owner has read the choices that neither the brief nor the shared files make (list below).
6. `check` finds nothing, `write` has run, and the pull request is merged. The owner tags the commit on
   `main`, not the one on the branch: a rebase changes the commit hash.

After the tag nothing in the plan is filled in. The values of the six cut-offs, `artefact_sha256` and the
chosen cut-off go into `policy/policy-v1.json`.

Choices for the owner, all proposals of the session:

- Golden scores: rank rule, ties, six decimals; a model answer without a score is escalated.
- LLM leg: temperature 0.7 (**waits for the owner**), at most 200 tokens, at most two calls per sample and start, the certificate procedure on
  `calibration` only and `test` as description.
- Smoke run, **waits for the owner**: go on with at least 36 of 40 readable answers.
- Holdout: a failure after the counter uses the read up; the plain score does not treat ambiguous tasks
  apart; with nothing certified the policy score is empty.
- Drill: an alarm before the swap is a false alarm and not a detection; an invalid stream is repeated at
  most twice.
- Drill replay, **waits for the owner**: batches of 10, one batch per second (10 tasks per second),
  12 seconds of waiting after the reset, one opening batch with `seq_no` 9999 outside every count.
- Calibration report: 10 bins of equal width, 2,000 bootstrap resamples.
