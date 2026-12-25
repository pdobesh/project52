# Decisions of Brief 16

## Who wrote what

The coding agent (Claude, Claude Code) wrote all code, tests, fixtures and documents of this folder, the shared
root files and the workflows, from the brief and the plan. The owner decided the questions of the plan, the
interfaces and the settings. **The owner has not reviewed the code line by line.** A row below says "reviewed"
only when the owner said so.

## Decided by the owner

|Decision|Note|
|---|---|
|Plan of Brief 16 approved|`PLAN.md`|
|Interfaces 1.1 and 1.2, with `rl-ds-fn-probe`|`ds-interfaces-v1.md`|
|Holdout seed of at least 128 bits|the generator refuses a shorter one|
|`evalruns-v1` without Brief 10|frozen now, Brief 10 later|
|Prompt B differs from A by one explaining block|the prompt texts still need approval|
|Grid levels of the simulation|`sim/README.md`|
|Order of live runs; a shared queue module|`contracts/live-call-contract-v1.md`|
|Manual destroy input for `20-sandbox` in `terraform.yml`|approved on 2026-12-24 for Brief 20|
|EC2 exceptions in the bootstrap rules for the sandbox network of Brief 20: `Describe*` on `*`; `vpc/*`, `subnet/*`, `security-group/*` under both tags; one fixed statement on `*` for the sandbox function|approved on 2026-12-25; a departure from "exact resource names"|

## Open, waiting for the owner

|Question|Where|
|---|---|
|Approve prompts A and B, and the temperature of 0.00001 (the alternative is 0.7)|`plan/`|
|Accept ADR 0001 and ADR 0002|`docs/adr/`|
|Label noise 5 in 100 and the other noise settings before the freeze|`labsim/README.md`|
|The 0.93 rule with its Monte Carlo error, the ranges of the claims, the control that looks after every task|`sim/README.md`|
|Form of the package variable in `terraform.yml`; the registry sort key `item_id`; `tf-admin` for teardown|`ops/README.md`|
|New names: `run.json`, `finished.json`, `EVALQ_*`, `sim-result/v1`|`contracts/`|
|`docs/site/` lies outside `brief-16/`|`site/build.py`|
|A side record per attempt for Brief 20 (a new queue call and a change of `pull_results`), outside the plan of Brief 16|`evalqueue/`|
|A probe bucket with a digit in its name, for the operator only (Brief 18): asked on 2026-12-25; the answer "continue to finish the brief" was taken as a yes and needs confirmation|Brief 18|
|The plan file states power 0.82 (the value of the brief); the exact calculation gives 0.826. Keep or change before the tag|`plan/`|
|The t interval claim failed in a rehearsal of the full grid (not a result, commit of zeros): 19 cells with 30 tasks, rate 0.85, 3 or 5 trials, coverage 9,084 to 9,257 of 10,000, limit 9,300. What to do about the method, its stated range or the check before the real run|`sim/README.md`|
|Reported by Brief 20, needed before its live run: the detail files (`brief-20/results/detail/*.ndjson`) written inside `evals-live.yml` are lost with the runner, because the workflow uploads nothing and `Queue.save_detail` takes only the suite `probe` (see the side record above)|`evalqueue/`, `evals-live.yml`|
|The call cap of a suite of Brief 20 is counted per job and starts again at 0 after `--resume`; across jobs only the budget of the brief holds|`brief-20/evals/run_suite.py`, `evalqueue/`|
|`pull_results.py` takes `eval-result-v1` and `predictions-v1` lines, so it refuses `drill-result/v1` of Brief 20|`tools/pull_results.py`|
|`.claude/settings.json` deny patterns for owner-only tools (`teardown.sh`, `check_denied_read`), proposed by Brief 18|`.claude/`|
|Build steps run in jobs that may ask for a token; the fix needs a pinned artifact action|ADR 0002|

## Alternatives rejected

- An interval over pooled trials as a shortcut for several trials: refused in code.
- Stopping at p below 0.05 after every task: kept only as a negative control.
- Publishing the saved Terraform plan as a workflow artifact: the repository is public.
- Copying the raw result file of Brief 5 into Git: it holds model answers; a script extracts counts instead.
- A protection check for GitHub environments inside the workflow: it would run inside the environment already.
  A manual check stands in `docs/runbook-first-push.md`.
