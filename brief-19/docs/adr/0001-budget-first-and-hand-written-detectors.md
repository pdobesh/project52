# ADR 0001: False-alarm budget first, hand-written detectors

## Status

Proposed.

## Context

A monitor can be made to detect almost anything by lowering its limits, at the price of false alarms.
If limits are chosen after the drifts are seen, the detection counts describe the tuning. Batches of one
stream are not independent for a CUSUM. A managed monitor for this task is closed to new customers.

## Decision

- **Budget before injection:** each monitor alarms on at most 10 of 1,000 control batches.
- **Two control sets:** `control_a` only sets limits, `control_b` only checks them. Limits are not
  changed after the check.
- **Two budget rules, both must hold:** at most 10 alarming batches of 1,800, and at most 8 of 30
  streams with a false alarm. The stream is the unit; the batch bound assumes independent batches and is
  reported with that note.
- **The calibration target is divided** between the per-batch tests and the CUSUM of a monitor. The
  per-test level of the brief alone would use the whole target.
- **Hand-written detectors** with `numpy` and `scipy` distributions: the same code runs offline and in
  the function, run lengths can be tested against known values, and the package stays small.
- **Zero or missing share:** the expected share in the chi-square test has a floor of five divided by the
  number of values, so that one random zero cannot alarm.
- **Hash mismatch** of the model, thresholds or reference: stop with an error and write nothing.
- **Order:** the plan with the thresholds hash is tagged before `control_b` and `drift` are scored.

## Consequences

- By planning calculation under independent batches, the two rules together pass with probability about
  0.95 at a true rate of 3 per 1,000 and about 0.60 at 5 per 1,000. These are not measurements.
- With the default calibration target of 5 alarms in 1,800 batches the same kind of calculation gives about
  0.88 per monitor and about 0.69 for all three together, lower than the plan assumed (about 0.91 with a
  target of 3). The target is an open question of the owner (C in `PLAN.md`).
- Limits set from a handful of alarms are imprecise. A failed check on `control_b` is possible and stays
  in the table.
- Independent batches are an assumption; the method table on correlated noise estimates what it costs.
- We maintain the detectors and their tests ourselves.
- The scorer has no fallback rules, so a mismatch gives no answer. This deviates from `CLAUDE.md`, which
  says that the rules answer when a model digest differs from the manifest.

## Alternatives

- One rule over pooled batches: the batch is not the unit.
- The fixed per-test level of the brief: exceeds the target together with the CUSUM.
- Limits tuned on the scored streams: optimistic by construction.
- SageMaker Model Monitor: closed to new customers.
- `river` detectors: optional baselines, not the monitor.
