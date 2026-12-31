# ADR 0001: release path of the model

Status: accepted by the owner, 2026-12-25

## Context

Brief 17 releases a small ONNX classifier from a pinned data snapshot to a served Lambda version with
an attestation, a human approval, a gate on golden requests, a weighted alias on replayed requests and
an automatic rollback.

## Decision

- One workflow, `.github/workflows/model-release.yml`, started by hand, with two jobs that need
  `id-token: write`: `train` (role `rl-ds-ci-train`, also `attestations: write`) and `release`
  (environment `ds-release`, role `rl-ds-ci-release`, `attestations: read`).
- The registry of record is the write-once files in `rl-ds-registry`, the items in the table
  `rl-ds-registry` and a Git tag set by the owner.
- The `release` job takes artefact hashes only from the `train` job of the same run.
- The alias item is written before the alias is moved, so an interrupted job cannot send a rollback to
  the wrong version.
- The serving function answers with fixed rules when the digest differs or the switch is not `true`.

## Deviations from the brief

| Step | Brief | This path | Reason |
|---|---|---|---|
| 10 | Session A ends with the demo in AWS | Session A is offline, the demo comes between the sessions | roles and base stack come from Brief 16 |
| 12 | plan written in Session B, tagged before the first drill | written in Session A, tagged before the first live call | `CLAUDE.md` |
| 12 | release part only | also the measurement part of the scoreboard | `CLAUDE.md` |
| 0 | probe after the apply of `17-serve` | first wave before the bootstrap, second before `17-serve` | the probe decides limits the stack sets |
| 0 | parts for plan and apply roles only | also a part for `rl-ds-operator` | the second probe wave runs under it |
| 0 | four new roles | also `rl-ds-fn-probe` | a test function must not hold live permissions |
| 0 | `rl-ds-ci-train` only writes | it also reads `models/`; the operator may call `live` (question 13, approved 2026-12-26) | retry and switch drill |
| 9 | rollback acts on every alarm event | an event older than the last alias change is only logged | a second event would undo a healthy version |
| 9 | rollback acts on every alarm event | it does not move the alias for alarm data older than the last alias write (added after the ADR was accepted; this row accepted by the owner, 2026-12-25) | the minute of a removed canary would undo a restored version; so a fault in the first minute after promotion can be missed once the release job has made its last alarm check |
| 13, 17 | p0 and cascade threshold from calibration | both from out-of-fold predictions on train | labels stay unused for Brief 18 |
| 13 | gate rejects on errors and few correct answers | it also rejects a fallback answer or another version | it could pass without the model |
| 14 | alias moved, then the item | item first | rollback after an interrupted job |
| 15 | not said where drill models come from | the `train` job builds them before the approval | the release role cannot write `models/` |
| 14a, 15 | no step for the hand-over | hand-over after the first release, alias restored after the drill | Brief 18 needs one artefact |
| 14a | the `llm` rows may be appended later | only before the first commit of the handover file (added after the ADR was accepted) | Brief 18 pins the hash of the whole file |
| 16 | artefact attested by another workflow or branch | a valid bundle verified against another branch (question 15, approved 2026-12-27) | attestation is allowed in one workflow |
| 17 | cascade on all of `test` | on the large set only the escalation columns | no model answers and no call budget there |
| 18 | README starts with the release table | it is the first table, after the opening sections | README order of `CLAUDE.md` |
| hand-ins | live prefix `inference-log/` for Brief 19 | SHOULD only | `ds-interfaces-v1.md`, section 8 |

## Consequences

The demo of 2026-12-28 exercised the alias update with its revision and the verification of the
attestations. The drill of 2026-12-30 exercised the alarms, their history and the rollback function in 8 runs.
The clean-up of a cancelled job is still an assumption.
