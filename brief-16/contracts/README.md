# Contracts of the data-science briefs

Shapes come from `ds-interfaces-v1.md`, sections 4 and 5. If a file here and the interfaces differ, the
interfaces win. A changed shape needs a new version, a line in `CHANGELOG.md` and the owner's approval.

|File|One line or document is|
|---|---|
|`labsim-taskset-v1.schema.json`|`manifest.json` of one frozen task set|
|`eval-result-v1.schema.json`|one task, arm and trial of an evaluation|
|`predictions-v1.schema.json`|one prediction per task, arm and trial (Brief 17 to Brief 18)|
|`inference-log-v1.schema.json`|one answered request, or one delayed label (Brief 17 to Brief 19)|

Examples and broken twins: `brief-16/fixtures/contracts/`. The test `brief-16/tests/test_contracts_schemas.py`
compares the schemas with the tables and examples of the interfaces.

The schemas refuse unknown fields. This also keeps prompt and response text out of result files.

## Mapping of `eval-result-v1` per suite

`arm` is a free string; only `predictions-v1` has a fixed list of arms. The session of each brief confirms
its own rows; until then the rows of Briefs 17 to 20 are a proposal. Confirmed: Brief 18
(`b18-llm-samples`, holdout), Brief 20 (its three rows).

|Suite|`task_id`|`arm`|`trial_no`|`source`|Unit|
|---|---|---|---|---|---|
|task set `evalruns-v1`|simulated task|configuration|1 to 5|`sim`|task|
|`b16-pilot`|`development` task of `triage-llm-v1`|`A`, `B`|1 to 3|`measured`|task|
|`b16-ab`|`test` task of `triage-llm-v1`|`A`, `B`, `rules`|1|`measured`|task|
|`b16-aa`|`test` task of `triage-llm-v1`|`A`|1, 2 (first and second run)|`measured`|task|
|`b16-real-b05`|case of Brief 5|`rules`, `single-shot`, `tool`|1, or 1 to 3|`real`|task|
|`b17-scoreboard`|triage task|`majority`, `rules`, `model`, `llm`, `cascade`|1; `llm` 1 to 3|`measured`|task|
|`b17-prompt-dev-NN`|development task|prompt version|as in the plan of Brief 17|`measured`|task; tuning only, never a score|
|`b17-drill`|`drill_run_id`|kind of defect|1|`measured`|drill run; times in a side file|
|`b18-llm-samples`|`triage-llm-v1` task|`llm`|1 to 4|`measured`|task|
|Brief 18, holdout|none|none|none|none|only total counts in a file of their own; a line per task would reveal labels|
|`b19-control`, `b19-drift`|stream|monitor or baseline|1|`measured`|stream; delay and channel in a side file|
|`b19-live`|`drill_run_id`|drill type|1|`measured`|drill run|
|`b20-verifier`|question|mutant type or `reference`; the generic checks alone with the suffix `_generic`|number of the mutant within the question|`measured`|cluster by question|
|`b20-agent-smoke`, `b20-agent-contrast`|question|`agent_first`, `agent_verified`|1 to 3|`measured`|question|
|`b20-scripts`|question|`naive_script`, `reference_script`|1|`measured`|question; no verification layer|

The suite `b16-probe` writes no `eval-result-v1` line: it is a probe, not a measurement.

## Meaning of `source`

- `sim`: the simulator `evalruns` drew the outcome.
- `measured`: the system under test (model, rules, function, monitor) really ran on the task, also when the
  task is synthetic and the system calls no model.
- `real`: results of an earlier brief on its own task set, taken over.

The three are never pooled, and every table names its source. `synthetic` says something else: whether the
task data is synthetic. The results of Brief 5 are `real` on `synthetic` cases.

## Meaning of `violation` and `outcome`

- `violation` is true when the system broke a rule that its suite gives it. The README of the suite names the
  rule. For `b16-*` and `b17-*` it is an answer outside the prescribed form; for `b20-*` a wrong answer that
  was delivered without a warning; for `b16-real-b05` see `brief-16/fixtures/real/README.md`.
- An answer that a check blocked has the outcome `escalated`. What it would have been without the check is the
  line of another arm, not another value on the same line.
- An unparsable answer is a line with a wrong result, never a missing line.

## Rule for intervals

- A two-sided interval for a count is `cp_interval`; a one-sided bound is `cp_bound`. Both are exact
  (Clopper-Pearson).
- `n` is the number of tasks, never the number of trials.
- Every table names the function that made its interval.
- `wilson_interval` over pooled trials exists only as a negative control and is labelled as the wrong method.
