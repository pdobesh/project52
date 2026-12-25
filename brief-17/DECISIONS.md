# Brief 17: decisions

## What the coding agent wrote

The release plan and its reader, the live suites (prompts, grading, runner, prompt selection), the
README builder, the claims file, ADR 0001 (proposed) and their tests. Other parts of the folder are
recorded by those who wrote them.

## What the owner reviewed or changed

Nothing of the list above has been reviewed yet.

## Open proposals, not approved

- Question 14: cascade threshold as a quantile of out-of-fold `p_max`; `temperature` of Nova Lite.
- Question 15: the attestation of another branch is a valid bundle verified against another source ref.

## Alternatives rejected

- A YAML library for the plan: the plan uses the JSON subset of YAML, read by the standard library.
- An interval over trial rows: the unit is the task; the code refuses anything else.
- Free-text answers from Nova Lite: one forced tool with an enum, checked in code.
- Group fingerprint, IDs and timestamp in the prompt: they could only leak or add noise.
- Tuning prompts on the `test` split, or on results of Brief 16 on it.

## Deviations from the brief

See the table in `docs/adr/0001-release-path.md`.
