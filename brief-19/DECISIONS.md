# Brief 19: decisions

## What the coding agent wrote

| Path | Commit |
|---|---|
| `PLAN.md`, `docs/plan/` (first version) | `200e0a6` |
| `PLAN.md` (60-batch drift streams, two questions closed) | `534a9f7` |
| Generator, monitor, scoring, stack, drill tool, offline checks, closing documents | `38fdf17` |
| Step 13 checks, verify mode, detail schema | `227a67f` |
| Frozen `stream-v1`, stamped stub set, method tables | `db57714` |
| Fixes before the tag, result and live tables, claims and README checks, more tests | `aa715d2` |
| Calibration on `control_a`, filled analysis plan, demo output | `223fd26` |
| Renamed leak test, record of the owner's decisions A to C | `67e3a9e`, `94fe927` |
| Fixes of the scored stream range, the live drill and the switch-off | `cb78854` |
| Record of the plan tag | `97c8040` |
| Scored results of `control_b` and `drift`, figures and tables | `1ded01c` |
| Probe handler and its package script, drill rehearsal, runbook update | `87a4679` |
| Claim notes updated after the tag and the scoring | `0dab524` |

The assignment `BRIEF.md` is kept unchanged.

## What the owner reviewed or changed

Only what the owner actually said is recorded here. Everything else is "not reviewed". The code, the tests,
the data set, the method tables and the closing documents are **not reviewed yet**; the rows below are about
the plan and settings.

| Date | What | Result |
|---|---|---|
| 2026-12-24 | `PLAN.md`, compared with the originals | approved |
| 2026-12-24 | Length of a drift stream | 60 batches |
| 2026-12-24 | `iam:PassRole` for the probe | only for `rl-ds-fn-*` roles and Lambda |
| 2026-12-24 | `docs/lab-settings.md` | approved |
| 2026-12-24 | `ds-interfaces-v1.md` 1.2 | approved |
| 2026-12-24 | Shape of the commands written for the owner | WSL bash, profile for one command |
| 2026-12-24 | Whether to implement the phases | implement them |
| 2026-12-25 | Questions A, B and C of `PLAN.md` (below), asked before the tag | keep the defaults |
| 2026-12-26 | Tag `plan-b19-v1` | created and pushed by the owner, who asked the session to score |
| 2026-12-26 | ADR 0002 (question 6 of `PLAN.md`) | accepted (date recorded in the ADR) |
| - | Code, tests, `stream-v1`, method tables, `README.md`, `DECISIONS.md`, `TALK.md`, ADR 0001, `validation/claims.yaml` | not reviewed yet |

Decided by the owner on 2026-12-25 (defaults of `PLAN.md`, table "Rozhodnutí před tagem"):

- A. `broken_feature`: accept the affected feature or the zero-share channel as correct; print the strict
  count beside it.
- B. Accuracy CUSUM limit: calibrate it instead of using the value in the brief.
- C. Calibration target on `control_a`: 5 alarms in 1,800 batches (not 3).

Still open:

- D. How `19-monitor` is destroyed after the drills: closed. The owner approved the manual `destroy_stack` input of
  `terraform.yml`; the stack was destroyed on 2026-12-31.

Questions 8 and 9 of `PLAN.md` ("Otevřené otázky") are open too. Question 6 is answered by the accepted ADR 0002.

- 2026-12-29: the owner confirmed the claims C19-01 to C19-03 and C19-05 to C19-09 from the list of evidence paths.
  C19-04 stays not met: CI does not replay the alarm log.
- 2026-12-30: the owner confirmed the claims C19-10 to C19-13 (live drills, plan summary, budget read).
- 2026-12-31: the owner confirmed the claim C19-14 (stack destroyed, leftovers listed).

## Data and results so far

- `stream-v1` is frozen: generator at commit `38fdf17`, 2,180,000 tasks, two builds byte-identical. The
  hashes are in `fixtures/labsim/v1/stream-v1/manifest.json`; the rows are not in Git.
- Noise check of the generator at S = 0.80: 4056 errors of 20,000, inside the planned band of 3800 to 4200.
- Method tables: `results/detail/method-tables-v1.json`, source `sim`. They are simulations of the method,
  not measurements of a monitor.

## Alternatives rejected

| Alternative | Why not |
|---|---|
| EventBridge Scheduler | needs an execution role and a second `iam:PassRole` |
| S3 event trigger | the plan excludes it |
| SageMaker Model Monitor | closed to new customers |
| A calibration target of 3 alarms in 1,800 batches (question C) | the owner kept the target of 5 |
| One budget rule over pooled batches | the unit is the stream; both rules must hold |
| The per-test level of the brief beside the CUSUM | the monitor would exceed its calibration target |
| `river` detectors in the required part | optional baselines only (SHOULD) |
| Invoking the monitor from the drill workflow | does not test the schedule and needs one more permission (ADR 0002) |
| Reading metrics with `GetMetricData` | always charged (ADR 0002) |
| A GitHub environment with an approval for every drill run | listed as rejected in ADR 0002 |
| Writing the result before sending the metrics | a crash in between would lose the metrics; at-least-once delivery is accepted |

## Errors found in the plan and how they were fixed

- The per-test level of the brief uses the whole calibration target, and the CUSUM adds more: the target
  is divided between the tests and the CUSUM.
- A single random zero could trip the zero-share test: the expected share has a floor.
- Eight live waits do not fit one role session: one job and one session per stream.
- The monitor role must not read `drill/<drill_run_id>/result/`: under `drill/` it reads only batches,
  labels and the index.
- The role also has to read `monitor/`, not only write it.
- A rebase merge changes commit hashes: the data set is frozen only after the generator is on `main`.

## Calibration (source measured, `control_a` of `stream-v1` only)

- Alarm batches of 1,800 with the chosen limits: data drift 5, prediction drift 4, accuracy 2 (target 5).
  These counts set the limits, so they are not the budget check.
- One configuration per monitor was tried. Reference error on the monitoring rows: 3270 of 16159.
- Expected error after `concept_swap` 5747 of 16159 and after `unseen_class` 0.362, both computed from
  the reference set; no drift stream was read.

## Scoring (2026-12-26)

- The owner created and pushed the tag `plan-b19-v1` and asked the session to score. `control_b` and
  `drift` were scored once (run `b19-20261226T114601Z-f29147a9`); the results were not edited.
- `ci/heavy.sh` rebuilt the set (364 of 364 files equal) and recomputed the result files (equal).
- The text of README section 2 is a proposal of the coding agent; the owner has not decided.

## Not run or not verified

- Probe `p5-lambda-package`: not verified. `19-monitor` destroyed on 2026-12-31 (run 52931507272),
  leftovers in `validation/evidence/teardown.txt`.
- Live drills: run on 2026-12-30 (runs 52741234920 and 52787240040, `results/b19-live.ndjson`).
- Cost: not measured.
- `ci/offline.sh` as a whole: passed on 2026-12-26 in a copy on the WSL disk (519 tests, 477 s). On GitHub the job
  `brief-19` passed for `1ded01c`, while the `ci` run as a whole failed (`handover/README.md`).

## Deviations

Changes of the plan after the tag `plan-b19-v1` go to `plan/deviations.md`; that table has no row. Intended
differences from the brief are listed in `PLAN.md`. Known deviations before the tag:

- **Model hash mismatch fails closed.** `CLAUDE.md` says that the rules answer when a model digest differs
  from the manifest. The scorer of this brief has no fallback rules: it stops and writes nothing.
- **Budget for all three monitors.** The chance that all three monitors meet the budget is lower than the
  plan assumed: about 0.69 with the target of 5 in 1,800 (about 0.91 with 3 in 1,800). A planning
  calculation, not a measurement.

## Understanding check

The five questions of the brief: not answered yet (date: none).
