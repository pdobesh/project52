# Brief 16: Evaluation science for agents and models

Read `CLAUDE.md`, `docs/lab-settings.md`, `ds-interfaces-v1.md` and `reference-ds-stack.md` before you write code. This brief owns the shared files: the other four sessions start from what you commit first.

## Goal

The lab gets one way to measure agents and models, and that way is itself measured. A seeded simulator, `labsim`, makes task outcomes with a known pass probability and a known correlation between trials. A small package, `evalstats`, holds intervals, paired tests, the detectable difference and a stopping rule. A simulation study in CI estimates coverage, false-positive rate and power of every method at the lab's sample sizes; two wrong methods must fail it. Then two configurations of Nova Lite are compared live, through one shared queue, under a plan fixed, hashed and tagged before the first call. The results of Briefs 5 and 10 are analysed again, and a static site shows it all.

## What it proves

Evaluation design as engineering: the task as the unit, the detectable difference stated before the run, a plan that is pre-specified, hashed and tagged, a stopping rule in place of peeking, methods checked by simulation before use. Shared platform work: one bootstrap, one role per workflow file, a queue with a lease and a call budget. It answers NIST AI 800-3 (February 2026: model the item effect; benchmark accuracy is not generalised accuracy) and the plan-before-test idea of draft EU GMP Annex 22, sections 4 and 7.

## Size

Two sessions of about five hours. Session A, offline: shared files, simulator, statistics, plan, simulation study. Session B: the stack `16-base`, the queue, the live comparison, the re-analysis, the site. Live calls: 1,160 planned, cap 2,000. Planned cost about 1.5 USD (estimated from third-party token prices), cap 3 USD.

## Day-one inputs

- Commit 0 from the owner: `CLAUDE.md`, `docs/lab-settings.md`, `ds-interfaces-v1.md` and `reference-ds-stack.md`. You write the schemas in `brief-16/contracts/` from the interfaces file first. Copy from `project51`, at a commit the owner pins, and adapt the names: `tools/oidc_env.sh`, `tools/apply.py`, the golden-file policy tests, `.claude/settings.json` and `.claude/agents/public-repo-security.md`.
- The committed results of Briefs 5 and 10, copied to `brief-16/fixtures/real/` at commits the owner pins, with repository, commit, path and SHA-256. If per-trial rows are missing, say so and use per-task counts.
- Nothing from Briefs 17 to 20. Later they hand in `brief-NN/results/*.ndjson` and `brief-NN/validation/claims.yaml` for the site.

## Session A: shared files, simulator, statistics, plan

0. **Probe and permissions.** Write `brief-16/probe.yaml` and `brief-16/tools/probe_ds.py`, which runs the `probe.yaml` of every brief. Entries here: one `Converse` call to `amazon.nova-lite-v1:0` (a paid smoke call), the Bedrock quotas, a conditional write to DynamoDB, the claims of a first OIDC token. Write `brief-16/bootstrap/` with `brief-16/bootstrap/policies/` and `brief-16/bootstrap/roles.yaml`: it creates `rl-ds-ci-plan`, `rl-ds-ci-apply`, `rl-ds-ci-eval` and `rl-ds-operator` (the owner's role; read-only until a part adds a right), holds the one `iam:PassRole` statement (roles `rl-ds-fn-*` under `/rl/ds/`, to Lambda only) and reads the parts the other briefs hand in.
1. **Shared workflows.** `ci.yml`: one fixed job per brief runs `brief-NN/ci/offline.sh`; the summary job `ci` is the only required check; no path filter, no AWS. `terraform.yml`: plan with `rl-ds-ci-plan`, apply with `rl-ds-ci-apply` through the environment `ds`. Guards in the required check: no pickle, no resource billed by the hour, valid fixtures, equal task-set hashes.
2. **`labsim.core`** in `brief-16/labsim/`: the seed rule of `ds-interfaces-v1.md` (test the check value), the writer and validator for `labsim-taskset/v1`, opaque IDs. The same seed must give the same bytes.
3. **Family `evalruns`.** Trial t of configuration c passes task i when `z(p_c)+sqrt(rho_T)*u_i+sqrt(rho_I)*w_ci+sqrt(1-rho_T-rho_I)*e_cit>0`; `u`, `w`, `e` are standard normal, `z` is the normal quantile. The pass probability is exactly `p_c`. Compute the binary intraclass correlation and the share of tasks on which two configurations disagree from the bivariate normal and test them: at `p=0.6` the correlation is 0.33, 0.49 and 0.71 for `rho_T+rho_I` of 0.5, 0.7 and 0.9; two equal configurations disagree on 0.32 of tasks at `rho_T=0.5`. Add the logistic-normal model of NIST AI 800-3, a mix with always-pass and always-fail tasks, and one scenario fitted to Brief 10. Freeze `evalruns-v1` (lines of `eval-result-v1` with source `sim`).
4. **Family `triage`.** Task and label lines as in `ds-interfaces-v1.md`. `dgp.yaml` publishes every noise setting; choose them so that a rule set fails on a stated share of tasks. Freeze `triage-v1` (`train` 3,000 in 750 groups of 4 variants; `calibration`, `test` and `holdout` 1,000 each, one task per group) and `triage-llm-v1` (`development` 60, `calibration` 200, `test` 200). The `holdout` split comes from a second seed that never enters Git: the owner runs the generator outside any session. Commit its task lines as `tasks.holdout.ndjson` and, of its labels, only `holdout_labels_sha256`.
5. **`evalstats`** in `brief-16/evalstats/`:
   - one rate: Clopper-Pearson interval and bound; t interval on per-task means; beta-binomial posterior on a grid for rates above 0.85; design effect;
   - gate: the smallest count whose one-sided 95% lower bound reaches a target (for 0.80: 28 of 30, 54 of 60, 87 of 100, 170 of 200);
   - pair: exact McNemar for one trial per task; paired t and sign-flip test on per-task differences; a non-inferiority bound;
   - detectable difference by exact enumeration; the rule of step 8.
   Test every function against `scipy` or `statsmodels` and against `brief-16/contracts/stats-golden-v1.json`, which you write (at least 40 cases; 0 of 30 gives 0.0000 to 0.1157). A function that gets trial rows without a task key raises an error.
6. **Detectable difference first.** `brief-16/README.md` opens with this table (exact McNemar, two-sided 0.05, power 0.80, in points; columns: share of tasks on which the configurations disagree):

   |Tasks|0.2|0.3|0.4|
   |---|---|---|---|
   |30|none|27.5|32.5|
   |60|16.5|20.5|23.5|
   |100|13.0|16.0|18.5|
   |200|9.5|11.5|13.0|
   |300|7.5|9.5|10.5|

   Three trials per task lift the power for a gain of 10 points at 100 tasks from 0.44 to between 0.64 and 0.90, depending on the variance split, which the pilot of step 13 measures.
7. **Analysis plan** `brief-16/plan/analysis-plan-v1.yaml`: estimand (difference in pass rate over tasks), unit, the one primary comparison, test and sides, stopping rule, detectable difference, task order, call cap, guard metrics (unparsable answers, cost per task), a deviations table. `plan_sha256` is the SHA-256 of the canonical YAML. The owner tags it.
8. **Stopping rule.** Each task is answered once by A and once by B. `b` counts tasks where only B is correct, `c` where only A is. `E=2^(b+c+1)*I`, where `I` is the integral of `t^b*(1-t)^c` from 0.5 to 1. Stop for B when `E>=20`. Stop for "no difference" when `(0.714/0.5)^b*(0.286/0.5)^c<=0.105`. Look after every 10 tasks; at 200 tasks: "no decision". At the design point (A 0.60, B 0.75, disagreement 0.35) the simulation estimates a false-positive rate of 0.018, power 0.82 and a mean of 104 tasks when B is better, 74 when it is not. For a gain of 10 points the power is 0.47. A stop for B needs at least 7 one-way disagreements.
9. **Simulation study** in `brief-16/sim/`, with an ADEMP card. Grid: 30 to 200 tasks, 1 to 5 trials, pass rates 0.3 to 0.95, `rho_T` 0.3 to 0.7, `rho_I` 0 or 0.2, differences 0 to 20 points. The full grid has 10,000 runs per cell (Monte Carlo error 0.22 points) and runs outside the required check; its result file is committed. `brief-16/ci/offline.sh` runs a fixed small grid with 2,000 runs (error 0.49 points). Rule: a method that claims 0.95 must reach 0.93 in its stated range. Expected: t interval about 0.95, but 0.88 to 0.92 at pass rates from 0.90, where the beta-binomial interval (0.96 to 0.97) takes over. Two negative controls must fail: a Wilson interval over pooled trials (0.83 to 0.87) and a test repeated at every look (false-positive rate 0.14 to 0.22).
10. **Skeleton demo.** `python -m evalstats.report brief-16/fixtures/real/` prints for Brief 5: "rules 15 of 15, agent 7 of 15 (0.21 to 0.73); 8 tasks differ, all one way; exact McNemar p=0.0078".

## Session B: base stack, queue, live comparison, site

11. **Stack** `brief-16/infra/16-base/`: buckets `rl-ds-registry-<account>-eu-north-1` and `rl-ds-runs-<account>-eu-north-1`, tables `rl-ds-registry`, `rl-ds-locks` and `rl-ds-budget`, parameter `/rl/ds/bedrock/rpm_cap` with the value 8.
12. **Queue** `evals-live.yml`, as in `ds-interfaces-v1.md`, section 9: started by hand; role `rl-ds-ci-eval`; it calls `brief-NN/evals/run_live.sh`. Lease item `bedrock-queue` in `rl-ds-locks` by conditional write. At most 8 calls per minute. Calls are counted per brief in `rl-ds-budget`; a call above the cap is refused. A job stops after 300 minutes or 2,400 calls with exit code 75.
13. **Pilot.** `brief-16/evals/run_live.sh pilot`: two single-call triage prompts, A and B, on the 60 `development` tasks of `triage-llm-v1`, 3 trials each: 360 calls. It estimates the disagreement share and the trial correlation. It never changes the stopping rule.
14. **Comparison.** `brief-16/evals/run_live.sh ab` on the 200 `test` tasks in the planned order: at most 400 calls. Then `brief-16/evals/run_live.sh aa`: A against a second run of A, at most 400 calls. It shows how often one configuration disagrees with itself.
15. **Analysis by the plan.** Report tasks used, `b`, `c`, `E`, the decision and the guard metrics. An interval after an early stop is biased: label it "descriptive".
16. **Re-analysis** of Briefs 5 and 10 (source `real`): passed k of n tasks, task-level interval, design effect, detectable difference, and the pooled-trial interval marked as the wrong method.
17. **Site.** `brief-16/site/build.py` reads `brief-NN/results/*.ndjson` and writes `docs/site/`, merged by pull request. Every table names its source.
18. **README tables** with these columns:
    - Simulation: method, scenario, covered k of 10,000, false positives k of 10,000, power at +10 and +15 points, mean width, verdict.
    - Live comparison: tasks used of 200, only B correct, only A correct, E, decision, calls, USD per task.
    - Real sets: configuration, passed k of n tasks, interval and method, design effect, detectable difference.

    Footer: "The simulation tests the methods, not the agent. Rates hold for labsim v1 or the named set. The unit is the task. A difference below the detectable difference is not interpreted."
19. **Closing files.** `brief-16/DECISIONS.md`, `brief-16/TALK.md`, `brief-16/validation/claims.yaml`, and `brief-16/docs/adr/0001-unit-and-primary-analysis.md`: why per-task means and exact tests are primary, and why one comparison, not a ranking.

## Hand-ins

- To all briefs: the schemas in `brief-16/contracts/` (`labsim-taskset/v1`, `eval-result-v1`, `predictions-v1`, `inference-log-v1`), `stats-golden-v1.json`, `labsim.core` at a pinned commit, the roles, buckets, tables and the queue.
- To Briefs 17 and 18: `brief-16/fixtures/labsim/v1/triage-v1/` and `brief-16/fixtures/labsim/v1/triage-llm-v1/`; they re-pin the hash. To Brief 18 also `holdout_labels_sha256` in the manifest.
- From the others: results and claims for the site.

## SHOULD

- Judge validation: Nova Lite grades evidence support on 100 recorded answers that the owner labelled. Report agreement k of 100 with an exact interval (90 of 100 gives 0.82 to 0.95). Limits: one rater; the judge grades its own model. Never in a gate.
- The pack built in CI from every `brief-NN/validation/claims.yaml`, called a "validation-style evidence pack modelled on draft EU GMP Annex 22 and the FDA draft framework; no regulated use; synthetic data".
- One code-based (Lambda) evaluator in AgentCore Evaluations: check with the probe.
- A mixed model (configuration fixed, task random) as a sensitivity table outside the required check.
- A Pages deploy workflow or Quarto, with a decision record. Results of Briefs 12, 14 and 15 when they exist.

## OPTIONAL

- An MLflow App as a read-only view of the runs: check with the probe.

## Known pitfalls

- Trials of one task are not independent: at a correlation of 0.5, 90 trials count as 45.
- McNemar over trial pairs has a false-positive rate of 0.07 to 0.09. Reduce to one value per task first.
- Fix the sides. For 0.60 against 0.75 on 30 tasks the power is 0.19 two-sided, 0.28 one-sided; 0.80 needs 130 tasks two-sided, 105 one-sided.
- Near the ceiling the t interval is too narrow: use the beta-binomial interval or the count gate.
- Nova Lite has no structured output. Parse strictly; an unparsable answer is wrong and is counted.
- The lease does not see the queue of `project51`, which shares the 10 requests per minute.
- Read the real claims from the first token before you write a trust policy.
- No ID, file name or `summary` may tell the class; the holdout seed and labels never enter Git or a log.

## Steps for the owner

- Pin the commits of Briefs 5 and 10.
- Create the environment `ds` (you as required reviewer, `main` only, no admin bypass) before `terraform.yml` first runs: GitHub may create a missing environment without a reviewer when a job names it (check). Apply the bootstrap and `16-base`; run the probe.
- Create the holdout split from the second seed. Freeze `labsim` v1 and tell the other sessions.
- Tag the plan. Start `evals-live.yml` for the pilot, the comparison and the A/A run, between sessions.
- Merge the site pull request.

## Acceptance checks

- CI is green without AWS: golden cases, schema and hash checks, the leak test, the small grid. A test fails when an interval is asked for pooled trials.
- The full-grid file shows every method and cell as a count of 10,000 with its Monte Carlo error. CI fails if a negative control passes.
- Rebuilding `triage-v1`, `triage-llm-v1` and `evalruns-v1` from the public seed gives the committed hashes; `tasks.holdout.ndjson` is checked by its hash only.
- Every live result row carries the `plan_sha256` of the tag, and the tag is older than the first live call.
- The comparison ended by a rule of the plan, with `b`, `c`, tasks used and `E`. The A/A run is reported. `rl-ds-budget` shows at most 2,000 calls.
- A second start of the queue while the lease was held was refused; evidence saved.
- The re-analysis and the site are built by CI from result files; every table names its source (`sim`, `measured` or `real`).

## Out of scope

Ranking more than two configurations. A mixed model or a judge model as a gate. Managed experiment services and Bedrock evaluation jobs. Any claim about users, traffic or production.

## Understanding check

1. Why is the task the unit, and what happens to an interval when 90 trials count as 90 observations?
2. What is the smallest difference a gate of 30 tasks can detect, and on which two quantities does it depend?
3. Why may you not test after every task and stop at p below 0.05? What does the stopping rule cost?
4. What does the simulation study show, and what does it say about the agent?
5. Which numbers are `sim`, `measured` and `real`, and why are they never pooled?
