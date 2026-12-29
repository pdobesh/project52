# Analysis plan of Brief 16

**Status: tagged.** The owner approved prompts A and B and tagged the commit on `main` as `plan-b16-v1` on
2026-12-28, before the first call of the pilot. This status is here and not in the plan, because the plan is hashed.

| File | What it is |
|---|---|
| `analysis-plan-v1.yaml` | the plan: one primary comparison, its stopping rule and everything that is fixed |
| `planfile.py` | `plan_sha256`, the check for unfilled fields, the planned task order |
| `deviations.md` | changes after the tag, outside the hash |
| `stopping_oc.py`, `stopping-oc.json` | how often the stopping rule is right or wrong at the design point |

Run from `brief-16/`:

```bash
python -m plan.planfile check    # lists what is still missing; a measured suite refuses to run until it is empty
python -m plan.planfile sha256
python -m plan.stopping_oc       # rewrites stopping-oc.json
```

Steps before the tag:

1. Freeze `triage-llm-v1`. `check` prints its hash; write it into `taskset.taskset_sha256`.
2. Write the SHA-256 of `labsim/triage_rules.py` into `baseline.rules_sha256`.
3. Run the suite `probe` and read whether the model keeps the answer format on the made-up incident.
4. The owner approves the prompts and tags the commit.
