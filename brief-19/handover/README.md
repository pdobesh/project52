# Hand-over of Brief 19: the workflow `drift-drills.yml`

`drift-drills.yml` in this folder is a proposal. Nothing under `.github/` was created, and nothing ran on
AWS or GitHub. The logic is `tools/drill.py`; `tests/test_drill.py` runs it against a fake S3 client.
The `prepare` command (rebuild and replay) is tested with stand-ins for the data and the model; it was
never run on a real stream.

## Before it is copied to `.github/workflows/`

1. The owner approves the file (it lies outside `brief-19/`).
2. ADR 0002 is accepted and names this file, the job `drill` and the role `rl-ds-ci-drill`.
3. The `public-repo-security` gate passes.
4. A message to the Brief 16 session: file name, role, jobs, concurrency group `drift-drills`.
   `pull_results.py` has to collect `drill/<id>/result/`.

## Before it is started (owner only)

- The stack `19-monitor` is applied and the tag `plan-b19-v1` exists.
- `fixtures/drill-log/offline-alerts-v1.ndjson` is committed: one line per alarm with `stream_id`,
  `monitor`, `batch`, `channel`. Without it `prepare` stops. `python -m b19_score.drill_log` writes it after
  the tag (plan step 12.6).
- The switch and the alarms are as in `docs/plan/steps-12-15.md`, step 15.

## Differences from `docs/plan/steps-12-15.md` (proposals)

- One tool `tools/drill.py` with `boto3` replaces `b19_score/live.py` and `tools/live_drill.sh`. The job
  installs `brief-16/requirements-live.txt` for it.
- There is no `plan/drill-selection-v1.json`: `drill.py select` computes the positions by the plan's rule.
  If the analysis plan needs its hash, commit that output.
- A missing result may be answered with `AccessDenied` (ListBucket limited to a prefix); the job then lists
  the key and waits on if it is not there.
- The labels carry the `labelled_at` of `b19_score.delayed_labels` (midnight), the same as offline.
