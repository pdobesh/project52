# Brief 18: Selective automation with a certified error bound

Read `CLAUDE.md`, `docs/lab-settings.md`, `ds-interfaces-v1.md` and `reference-ds-stack.md` before you write code.

## Goal

A decision function answers one question for every triage task: send the model's answer, or hand the task to a person. The line between the two is a cut-off on a score that is fixed before any label is seen. An exact binomial procedure picks the loosest cut-off for which "the error rate among automated decisions is at most X" holds with confidence 1 - delta, certified under the stated assumptions on this data. The bound stands on the classical model. The same procedure on Nova Lite is reported as description only. The sealed holdout is read once, through `holdout-score.yml`. A shift drill shows the bound ending, an audit chart noticing it and the function falling back to "escalate all".

## What it proves

Selective prediction with an honest statement: what is certified, from which sample, under which assumptions. Holdout custody: a sealed test set in its own bucket, one role, one workflow, a read counter. A decision service with an audit trail, a human queue and a fail-safe mode. It answers OWASP LLM07:2026 Misinformation (a confident wrong answer that nobody questions) and draft EU GMP Annex 22, section 9 (log confidence, set a threshold, flag "undecided") and sections 5.6 and 6 (test data never used in development, with an access log). No regulated use; synthetic data.

## Size

Two sessions of about five hours. Session A, offline: procedure, simulation, decision function, plan. Session B: the stack `18-decide`, the hand-over switch, the certificate, the LLM leg, holdout scoring, the shift drill. Live calls: 1,600 planned and at most 150 smoke calls, cap 2,000; 1,600 calls are 3.3 hours of queue. Planned cost about 0.7 USD (estimated from third-party token prices), cap 2 USD.

## Day-one inputs

- The schemas `labsim-taskset/v1`, `predictions-v1`, `eval-result-v1` and `stats-golden-v1` from `ds-interfaces-v1.md`.
- Your own stub in `brief-18/fixtures/stub/`: 60 triage cases and 20 LLM cases made with the seed rule, and a stand-in logistic model that writes `predictions-v1` lines.
- Later, by hand-over: `brief-16/fixtures/labsim/v1/triage-v1/`, `brief-16/fixtures/labsim/v1/triage-llm-v1/` and `brief-16/contracts/stats-golden-v1.json` from Brief 16; from Brief 17 `brief-17/handover/predictions-v1.ndjson` (arms `majority`, `rules` and `model` on `calibration`, `test` and `holdout`; arm `llm` on `test` of `triage-llm-v1` only), `brief-17/handover/golden-ids-v1.txt` (200 calibration tasks that this brief leaves out of its certificate) and the registry item `alias#live`. Re-pin every hash.

## Session A: procedure, simulation, decision function

0. **Probe and permissions.** `brief-18/probe.yaml`: a bucket policy that denies `GetObject` to every principal but one role (create, test, delete); a conditional write to DynamoDB; the claims of a token from the environment `ds-holdout`; the Nova Lite request schema has no log-probability field (check with the probe and record it). Hand in `brief-18/bootstrap/roles.yaml` and `brief-18/bootstrap/policies/`: the new roles `rl-ds-ci-holdout`, `rl-ds-fn-decide` and `rl-ds-fn-audit`, and the parts `rl-ds-ci-apply.brief-18.json.tftpl`, `rl-ds-ci-plan.brief-18.json.tftpl` and `rl-ds-operator.brief-18.json.tftpl` (put the one holdout label object; invoke `rl-ds-decide`) with the exact names of this stack.
1. **Score, fixed before labels.** Model leg: `s = p_max + 1` when the rules name the same class as the model, else `s = p_max`. Six cut-offs, strict to loose, are set from the scores of the 200 golden tasks alone, without their labels, so that about 0.20, 0.35, 0.50, 0.65, 0.80 and 0.95 of them pass. They are numbers in the plan before a label is read.
2. **Error.** An automated decision is wrong when its class differs from `label_observed` or the task is `ambiguous`. With trials, a task is wrong if any trial is wrong.
3. **Certificate** in `brief-18/b18_certify/`. For cut-off j in order: `m_j` automated tasks, `k_j` errors, `p_j = P(Bin(m_j, X) <= k_j)`. Accept while `p_j <= delta`; stop at the first failure; the last accepted cut-off is the policy. If the first one fails, the result is "nothing certified, escalate everything", and that is a valid result. Target: `X = 0.10`, `delta = 0.05`. The reported bound is the exact one-sided 95% upper limit for k of m. Test against the golden cases (`binom_cdf`, `cp_bound`) and these facts: 29 automated decisions without an error are the minimum for 0.10 (59 for 0.05); with 200, 500 and 800 automated decisions at most 12, 38 and 65 errors still certify 0.10.
4. **Simulation in CI** in `brief-18/sim/`: 10,000 simulated calibrations per scenario; scores are `N(d,1)` for correct and `N(0,1)` for wrong answers, `d = sqrt(2)*z(AUROC)`. Assert that the share of runs whose chosen cut-off has a true error above X is at most delta. A negative control must fail: naive tuning (take the loosest cut-off whose observed error is at most X) at 200 tasks breaks the target in about 0.22 of runs, the procedure in about 0.005.
5. **Planning table**, printed in `brief-18/README.md` before any result (simulated, `delta = 0.05`; in brackets the best share any rule could reach):

   |Accuracy, AUROC|Calibration tasks|X|Automated share|Nothing certified|
   |---|---|---|---|---|
   |0.85, 0.85|800|0.10|0.77 (0.80)|0.00|
   |0.85, 0.85|800|0.05|0.39 (0.65)|0.13|
   |0.78, 0.80|800|0.10|0.40 (0.50)|0.05|
   |0.78, 0.80|800|0.05|0.04 (0.20)|0.83|
   |0.85, 0.85|200|0.10|0.45 (0.80)|0.29|

6. **Calibration report**, description and not a gate: a reliability table with an exact interval per bin, the Brier score with a bootstrap interval over tasks, the risk-coverage curve. Beside every ECE print the value a perfectly calibrated model gives at that size: 0.022 at 1,000 tasks, 0.050 at 200, 0.070 at 100.
7. **Decision function** in `brief-18/b18_decide/`: one task line and its predictions in; `decision` (`automate` or `escalate`), answer, score and `policy_sha256` out. The policy file `brief-18/policy/policy-v1.json` holds the cut-off, X, delta, `taskset_sha256`, the model's `artefact_sha256` and `plan_sha256`. The mode comes from `/rl/ds/cascade/mode`: `certified` or `escalate_all`. Any other value, an unreadable parameter or another model digest means escalate all.
8. **Plan** `brief-18/plan/analysis-plan-v1.yaml`: estimand, unit, score, cut-offs, X, delta, error definition, audit chart, drill, call cap. Hash it; the owner tags it.
9. **Skeleton demo.** `python -m b18_decide.demo brief-18/fixtures/stub/` prints the certificate on the stub (automated m of n, errors k of m, bound, policy hash) and three decisions.

## Session B: stack, certificate, holdout, shift drill

10. **Stack** `brief-18/infra/18-decide/`: `rl-ds-decide` (role `rl-ds-fn-decide`; writes `decisions/dt=<day>/` in the runs bucket and items in `rl-ds-escalations`); `rl-ds-audit` (role `rl-ds-fn-audit`; schedule `rl-ds-audit`; writes `audit/`; may set `/rl/ds/cascade/mode`); the bucket `rl-ds-holdout-<account>-eu-north-1`, whose policy denies reads to every principal except `rl-ds-ci-holdout`; the tables `rl-ds-holdout-reads` and `rl-ds-escalations`; the parameter `/rl/ds/cascade/mode`; one alarm, `rl-ds-decide-audit`.
11. **Switch** to the hand-overs, re-pin the hashes, set the six cut-offs from the scores of the 200 golden tasks as in step 1. The owner tags the plan.
12. **Certificate** on the 800 `calibration` tasks that are not golden. Write `brief-18/results/certificate-v1.json` and result lines in `eval-result-v1` (outcome `correct`, `wrong` or `escalated`).
13. **LLM leg, description only.** `brief-18/evals/run_live.sh llm-samples`: 4 samples per task on the `calibration` and `test` splits of `triage-llm-v1`, 1,600 calls. Score: how many samples agree with the first. Run the same procedure and print what it certifies. Expect nothing: at accuracy 0.70 and AUROC 0.73 the simulation certifies nothing in 0.98 of runs with 200 tasks. Say so.
14. **Holdout custody.** The owner uploads `labsim/triage-v1/labels.holdout.ndjson` to the holdout bucket. `holdout-score.yml` (by hand, environment `ds-holdout`, role `rl-ds-ci-holdout`) takes `artefact_sha256` and `policy_sha256`. It writes the item for that pair into `rl-ds-holdout-reads` by conditional write and stops if the item exists. It reads the labels into memory, checks `holdout_labels_sha256`, scores the `holdout` lines of `predictions-v1` and writes counts to `holdout-scores/` in the runs bucket and to a job artifact. Commit that file unchanged as `brief-18/results/holdout-score-v1.json`. It holds two scores: the policy on the holdout, and the plain holdout score of the released model for Brief 17.
15. **Reading the holdout.** Report errors k of m automated with the exact one-sided upper and lower bounds. Rule of the plan: the certificate is contradicted when the lower bound is above X. In the simulation this happened in fewer than 0.01 of runs.
16. **Shift drill.** 20 drill streams and 20 control streams, each the 1,000 `test` tasks in a seeded order. In a drill stream the labels `error_burst` and `latency_regression` are swapped after task 500: the inputs stay, the truth changes. Half of the automated decisions are audited at random. `rl-ds-audit` runs a Bernoulli CUSUM: in control at 0.10, tuned to 0.25, limit 6. Simulated: a false alarm in 0.05 of runs of 500 audited decisions at an error rate of 0.10, in 0.003 at 0.07; median delay 51 audited decisions at 0.25 and 35 at 0.30. On an alarm it sets `escalate_all`. Run all 40 streams offline in CI first. Then the owner replays them through `rl-ds-decide` with `brief-18/ops/replay.py`; the live alarm positions must equal the offline ones.
17. **README tables.**
    - Certificate: leg, calibration tasks, X and delta, cut-off chosen, automated m of n, errors k of m, exact upper bound, holdout errors k of m with both bounds, cut-off that naive tuning would choose.
    - Drill: drill streams with an alarm k of 20 (lower bound), control streams with an alarm k of 20 (upper bound), audited decisions from swap to alarm (median, range), decisions automated after the alarm.

    Footer: "The bound is certified under the stated assumptions on this data: tasks exchangeable with the calibration set, one look, this model and these rules. It is an average over calibration sets, not a promise per task or per fault class, and it ends with any change of model, prompt, rules or fault mix."
18. **Closing files.** `brief-18/DECISIONS.md`, `brief-18/TALK.md`, `brief-18/validation/claims.yaml`, and `brief-18/docs/adr/0001-selective-risk-not-conformal-sets.md`.

## Hand-ins

- To Brief 16: `brief-18/ci/offline.sh`, the roles and policy parts in `brief-18/bootstrap/`, `brief-18/probe.yaml`, `brief-18/infra/18-decide/`, `brief-18/evals/run_live.sh`, `brief-18/results/*.ndjson`, `brief-18/validation/claims.yaml`. Tell the Brief 16 session about `holdout-score.yml`: it is the only file that may assume `rl-ds-ci-holdout`.
- To Brief 17: `brief-18/results/holdout-score-v1.json`, the holdout score of the released model.

## SHOULD

- A second target, X = 0.05 at the same delta, tested only after 0.10 passed and labelled secondary.
- Log-probabilities of another in-Region model as a score: check with the probe; the documentation is silent.
- The contextual grounding score as one more score, measured the same way.
- CloudTrail data events on the holdout bucket as a second read count. Check the price first.

## OPTIONAL

- Split conformal sets as a cross-check with MAPIE. They answer another question. With 1,000 calibration tasks and a 0.90 target the realised coverage lies between 0.884 and 0.915 in nine of ten calibration sets.
- Venn-Abers intervals for the model's probabilities.

## Known pitfalls

- Naive tuning looks harmless and breaks the target in about 0.22 of runs at 200 tasks (0.05 at 800).
- The first cut-off must pass at least 29 tasks without an error, or nothing can be certified. Do not start the grid too strict.
- Three trials of one task are not three tasks.
- Agreement of rules, model and LLM is not correctness. It is a score, and the certificate judges it.
- Nova Lite returns no log-probabilities, and stated confidence clusters near the top. Repeated samples are the only cheap signal.
- At these sizes ECE is mostly noise: a perfect model shows 0.050 at 200 tasks.
- An audit chart with its in-control level below X alarms on a system the certificate allows. In control at 0.05 with limit 4, an error rate of 0.07 alarms in 0.79 of runs of 500 audits. Set the level to X.
- After one look the holdout is validation data. A second score for the same artefact means nothing, so the counter refuses it.
- Holdout inputs are public; only labels are sealed. Predictions joined with holdout labels exist only inside the workflow.
- The bucket policy must also deny reads by the apply role and by the operator. Test both and save the masked errors.
- The parameter is cached for up to 10 seconds, so decisions can be automated after the alarm. Count them.

## Steps for the owner

- Merge the permissions; create the environment `ds-holdout` (you as required reviewer, `main` only) before `holdout-score.yml` reaches `main`; apply the bootstrap and `18-decide`; run the probe.
- Compare the SHA-256 of the holdout label file with `holdout_labels_sha256` in the manifest, then upload it. The operator may put that one object and can never read it.
- Tag the plan before the calibration labels are used.
- Start `evals-live.yml` for `llm-samples` between sessions. Start `holdout-score.yml` once and approve `ds-holdout`.
- Run the replay drill with the operator profile.

## Acceptance checks

- CI is green without AWS: the certificate against the golden cases; 10,000 simulated calibrations per scenario with a violation share of at most delta; the naive control fails.
- The plan tag is older than the first use of calibration labels, and `plan_sha256` is in every result line.
- The certificate table shows both legs as counts with exact bounds. The LLM leg is marked "description". "Nothing certified" is printed when it happens.
- `rl-ds-holdout-reads` shows one read for the artefact and policy. A second start was refused and a read with another role was denied; both are saved, masked. A leak test finds no holdout label in Git, logs or artifacts.
- Every decision record carries `policy_sha256`, `plan_sha256`, `taskset_sha256` and the model digest.
- The drill table has 20 drill and 20 control streams with exact bounds, and the live alarm positions equal the offline ones in 40 of 40 streams.
- With the parameter unreadable or the model digest changed, `rl-ds-decide` escalates everything: a test and one live record.
- `rl-ds-budget` shows at most 2,000 calls.

## Out of scope

A certificate for the LLM leg. Guarantees per task or per fault class. A learned combiner of scores. A user interface for the human queue. Retraining after the drill.

## Understanding check

1. What exactly is certified, and which assumptions does the sentence need?
2. Why does choosing the best-looking cut-off on the calibration set break the target, and how does the fixed order prevent that?
3. What can 200 labelled tasks certify, and what can 800?
4. Why is the holdout read once, and what would a second score be worth?
5. The fault mix changes. Which part notices, after how many audited decisions, and what happens to the decisions in between?
