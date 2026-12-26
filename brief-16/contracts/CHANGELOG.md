# Changelog of the data-science interfaces

One entry per version of `ds-interfaces-v1.md`. The file name stays; the title carries the version.

## 1.3 (2026-12-26, approved by the owner)

- `rl-ds-ci-train` also reads `models/triage-clf/*`, and the operator part of Brief 17 invokes `rl-ds-model:live`
  (question 13 of the plan of Brief 17).

## 1.2 (2026-12-24, approved by the owner)

- New runtime role `rl-ds-fn-probe` for the test functions of the probe.

## 1.1 (2026-12-24, approved by the owner)

New names and fields only; no existing field changed.

- Module `evalqueue`, the live-call contract, and a lease that is valid for 5 minutes.
- The one `iam:PassRole` policy is attached to `rl-ds-ci-apply` and `rl-ds-operator` only.
- `sandbox-run/v1`: new field `executor_contract_sha256`; `contract_sha256` is the analysis contract.
- `brief-NN/ci/heavy.sh` for tests outside the required check.
- `stream-v1`: the rows never enter Git; drift streams have 60 batches.
- Form of `drill_run_id`.
- Brief 18: `policy_sha256`, summary files, values of `/rl/ds/cascade/mode`.
- `registry-item/v1` for the table `rl-ds-registry`.
- `tools/mask.py`, probe resources, function packages, `plan/deviations.md`, `results/detail/`, and
  the hand-over folder for the fixtures of `b16-probe`.
