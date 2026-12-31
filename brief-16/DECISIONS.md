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
|Interfaces 1.3: two rights of Brief 17|approved on 2026-12-26; `contracts/CHANGELOG.md`|
|ADR 0002, jobs that may ask for an ID token|accepted on 2026-12-25, with the known limit on build steps; the two rows of `model-release.yml` on 2026-12-26|
|Holdout seed of at least 128 bits|the generator refuses a shorter one|
|`evalruns-v1` without Brief 10|frozen now, Brief 10 later|
|Prompt B differs from A by one explaining block|the texts were approved on 2026-12-28, see below|
|Grid levels of the simulation|`sim/README.md`|
|Order of live runs; a shared queue module|`contracts/live-call-contract-v1.md`|
|Probe wave 2 of 2026-12-28 ran in AWS CloudShell under the owner's console identity, not under `rl-ds-operator`, because the local connection could not be used|a deviation from the plan. Consequence: `b17-if-none-match` was refused by the writer rule of the registry bucket and says nothing about the conditional write; `p5-lambda-package` had no package uploaded|
|Prompts A and B and the temperature of 0.00001, unchanged|approved on 2026-12-28|
|Task sets frozen with 5 in 100 label noise and the other noise settings|2026-12-28; hashes in `plan/analysis-plan-v1.yaml`|
|Claim of the t interval at pass rate 0.85 only from 60 tasks|2026-12-28, after the full grid failed it in 19 cells with 30 tasks: a post hoc change, `sim/README.md`|
|ADR 0001, the task is the unit and one comparison is primary|accepted on 2026-12-28|
|Result rows pulled with `tools/pull_results.py` under `claude-ro` by the session|approved on 2026-12-29; the plan has the owner pull them as `rl-ds-operator`, which could not be taken. The tool checks the rows and writes only `results/`|
|Shared changes for Briefs 18 to 20: full history in `ci.yml` (job `heavy`) and `evals-live.yml`, `oidc_env.sh --claims-only`, two rows in ADR 0002; the holdout row of Brief 18 waits for its acceptance|preparation approved on 2026-12-29|
|The plan keeps power 0.82|2026-12-28; the exact value is 0.826|
|Manual destroy input for `20-sandbox` in `terraform.yml`|approved on 2026-12-24 for Brief 20|
|EC2 exceptions in the bootstrap rules for the sandbox network of Brief 20: `Describe*` on `*`; `vpc/*`, `subnet/*`, `security-group/*` under both tags; one fixed statement on `*` for the sandbox function|approved on 2026-12-25; a departure from "exact resource names"|
|The denied read of the holdout labels as `rl-ds-ci-apply` (2026-12-30)|the owner approved a hand-started job `denied-read-18` in `terraform.yml`. It runs the tool of Brief 18 from one pinned, reviewed commit, so a later change in that folder cannot run under this role|
|Destroy of `19-monitor` through `terraform.yml` (2026-12-30)|the owner approved adding it to `destroy_stack`, with the approval in `ds` and the saved plan. `stack.sh` lists it as retired, so a later run does not create it again|
|Destroy of `17-serve` the same way (2026-12-31)|the owner approved adding it, also retired; asked for by Brief 17|
|`18-decide` retired in `stack.sh` (2026-12-31)|approved by the owner before the removal by hand. The README asked for `18-decide` before `17-serve`; `17-serve` went first by oversight, without effect: `rl-ds-decide` does not call its functions|
|`16-base` and its two buckets stay until April 2027 (2026-12-31)|Git holds the results with checksums, but the raw records of single calls, drills and decisions exist only in the bucket `runs`. The account closes on 9 May 2027|
|Rules of the simulation: 0.93 with its Monte Carlo error, the ranges of the claims, the control that looks after every task|accepted as built on 2026-12-31; `sim/README.md`|
|Form of the package variable in `terraform.yml`, the registry sort key `item_id`, `tf-admin` for teardown|accepted as built on 2026-12-31; `ops/README.md`|
|Names `run.json`, `finished.json`, `EVALQ_*`, `sim-result/v1`|accepted as built on 2026-12-31; `contracts/`|
|`docs/site/` outside `brief-16/`|accepted on 2026-12-31; `site/build.py`|
|A probe bucket with a digit in its name, for the operator only (Brief 18)|confirmed on 2026-12-31, after the probe had run: the answer of 2026-12-25 had been read as a yes|
|A side record per attempt for Brief 20, and its detail files lost with the runner|closed on 2026-12-31 without a change of the queue: Brief 20 is finished|
|More deny patterns in `.claude/settings.json` for owner-only tools of Brief 18|not added (2026-12-31): the stack is gone|
|Build steps in jobs that may ask for a token|stays an accepted known limit (2026-12-31); the full fix needs a pinned artifact action that the lab settings do not list; ADR 0002|

## Open, waiting for the owner

Nothing about the measurement or the stacks. The venue of the talk is not chosen (`TALK.md`).

## Closed without a decision of the owner

|Point|How|
|---|---|
|The call cap of a suite of Brief 20 started again at 0 after `--resume`|fixed by Brief 20, commit `f275f3c`|
|`pull_results.py` refused `drill-result/v1` of Brief 20|it takes these lines since commit `092bc5b`|
|`18-decide` before the certificate of Brief 18 (2026-12-29)|the owner decided to apply it twice: with the placeholder policy, which escalates everything, and again after the certificate. An exception to step 9 of `docs/runbook-first-push.md`|
|Who may assume `rl-ds-operator` (2026-12-29)|the owner added their console role to the trust, applied from CloudShell. The local connection could not be used, and the console sign-in alone was refused. The role's rights did not change|

## Alternatives rejected

- An interval over pooled trials as a shortcut for several trials: refused in code.
- Stopping at p below 0.05 after every task: kept only as a negative control.
- Publishing the saved Terraform plan as a workflow artifact: the repository is public.
- Copying the raw result file of Brief 5 into Git: it holds model answers; a script extracts counts instead.
- A protection check for GitHub environments inside the workflow: it would run inside the environment already.
  A manual check stands in `docs/runbook-first-push.md`.
