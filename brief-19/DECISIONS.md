# Brief 19: decisions

## What the coding agent wrote

| Path | Commit |
|---|---|
| `PLAN.md`, `docs/plan/` (first version) | `200e0a6` |
| `PLAN.md` (60-batch drift streams, two questions closed) | `534a9f7` |
| Code, tests and closing documents | not committed yet |

The assignment `BRIEF.md` is kept unchanged.

## What the owner reviewed or changed

Only what the owner actually said is recorded here. Everything else is "not reviewed".

| Date | What | Result |
|---|---|---|
| 2026-12-24 | `PLAN.md`, compared with the originals | approved |
| 2026-12-24 | Length of a drift stream | 60 batches |
| 2026-12-24 | `iam:PassRole` for the probe | only for `rl-ds-fn-*` roles and Lambda |
| 2026-12-24 | `docs/lab-settings.md` | approved |
| 2026-12-24 | `ds-interfaces-v1.md` 1.2 | approved |
| 2026-12-24 | Shape of the commands written for the owner | WSL bash, profile for one command |
| 2026-12-24 | Whether to implement the phases | implement them |
| - | Code, tests, `README.md`, `TALK.md`, ADR 0001 and 0002, `validation/claims.yaml` | not reviewed |

Still open; the default is implemented and can change until the tag `plan-b19-v1`:

- `broken_feature`: accept the affected feature or the zero-share channel as correct; print the strict
  count beside it.
- Accuracy CUSUM limit: calibrate it instead of using the value in the brief.
- Calibration target on `control_a`: 5 alarms in 1,800 batches.
- How `19-monitor` is destroyed after the drills.

## Alternatives rejected

| Alternative | Why not |
|---|---|
| EventBridge Scheduler | needs an execution role and a second `iam:PassRole` |
| S3 event trigger | the plan excludes it |
| SageMaker Model Monitor | closed to new customers |
| One budget rule over pooled batches | the unit is the stream; both rules must hold |
| The per-test level of the brief beside the CUSUM | the monitor would exceed its calibration target |
| `river` detectors in the required part | optional baselines only (SHOULD) |

## Errors found in the plan and how they were fixed

- The per-test level of the brief uses the whole calibration target, and the CUSUM adds more: the target
  is divided between the tests and the CUSUM.
- A single random zero could trip the zero-share test: the expected share has a floor.
- Eight live waits do not fit one role session: one job and one session per stream.
- The monitor role must not read `drill/<drill_run_id>/result/`: under `drill/` it reads only batches,
  labels and the index.
- The role also has to read `monitor/`, not only write it.
- A rebase merge changes commit hashes: the data set is frozen only after the generator is on `main`.
- On a hash mismatch the scorer of this brief stops and writes nothing; it has no fallback rules, unlike
  what `CLAUDE.md` asks of a model loader.

## Not run or not verified

- Calibration, the `control_b` check, drift scoring and the two method tables: no results yet.
- Probe, apply of `19-monitor`, live drills, teardown: not run (owner steps).
- Cost: not measured.
- `ci/offline.sh` as a whole: not run by the author of this file.

## Deviations

Changes after the tag go to `plan/deviations.md`. No plan is tagged yet. Intended differences from the
brief are listed in `PLAN.md`.

## Understanding check

The five questions of the brief: not answered yet (date: none).
