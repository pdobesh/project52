# Selective automation with a certified error bound

Brief 18 of the lab series. **State on 2026-12-31: the certificate certified nothing, so every task is escalated. The holdout was read once
and a second start was refused. In the drill the alarm fired in 1 of 20 streams with swapped
labels. The stack `18-decide` was destroyed the same day.** A block that says "Not run" is a result that does not exist yet.

## 1. Problem

A model names the fault class of a triage task. Some answers are good enough to act on without a person, others are
not, and the model does not say reliably which. A confident wrong answer that nobody questions is the expensive case.
The question for every task is: use the model's answer, or hand the task to a person?

## 2. Decision

`b18_decide.core.decide` takes one task and its predictions and returns `automate` or `escalate`. It automates when a
score reaches a cut-off. The score is `p_max + 1` when a set of fixed rules names the same class as the model, else
`p_max`. The function escalates everything when

- the parameter `/rl/ds/cascade/mode` is not `certified`, or cannot be read (it is cached for up to 10 seconds);
- the prediction comes from a model with another digest than the one in the policy;
- nothing was certified.

It sees no label. It also does not look up which model is live: a new release is noticed only through the digest in
the predictions that it is given.

## 3. Metric and plan before the score

- **Metric:** the error rate among automated decisions. A decision is wrong when the class differs from
  `label_observed` or the task is ambiguous. The unit is the task, never a sample or a trial.
- **Target:** at most X = 0.10, with confidence 1 - delta = 0.95.
- **Procedure:** six cut-offs, from strict to loose, come from the scores of 200 golden tasks without their labels. On
  the 800 other calibration tasks each cut-off gets an exact binomial test in that fixed order. The first failure
  stops the procedure; the last accepted cut-off is the policy. If the first cut-off fails, the result is "nothing
  certified, escalate everything", and that is a valid result.
- **Plan:** `plan/analysis-plan-v1.yaml` is pre-specified, hashed and tagged (tag `plan-b18-v1`). Changes after that are in `plan/deviations.md`.

**Why the fixed order matters.** Picking the best-looking cut-off also picks lucky noise. With an order that is fixed
before the labels, a bad policy needs the first bad cut-off to pass its test, and that happens with probability at
most delta. Nothing after the first failure is considered.

**What shows that the cut-offs came first.** The calibration labels are public, so the time of the first look cannot
be shown. What can be checked: `tools/pick_cutoffs.py` takes no label file, and `--check` recomputes the six numbers
from the tagged rule, the predictions and the golden list. The rule leaves no freedom.

### What to expect: simulated before any result

<!-- BEGIN table:planning -->
Source: `sim`. 10,000 simulated calibrations per row, `delta = 0.05`, function `sim.calibrations.simulate`.

|Accuracy, AUROC|Calibration tasks|X|Automated share|Best of the six cut-offs|Best of any threshold|Nothing certified|Brief: share, nothing|
|---|---|---|---|---|---|---|---|
|0.85, 0.85|800|0.10|0.767|0.80|0.90|1 of 10,000 (0.000)|0.77, 0.00|
|0.85, 0.85|800|0.05|0.389|0.65|0.68|1,247 of 10,000 (0.125)|0.39, 0.13|
|0.78, 0.80|800|0.10|0.398|0.50|0.64|518 of 10,000 (0.052)|0.40, 0.05|
|0.78, 0.80|800|0.05|0.038|0.20|0.33|8,194 of 10,000 (0.819)|0.04, 0.83|
|0.85, 0.85|200|0.10|0.427|0.80|0.90|3,193 of 10,000 (0.319)|0.45, 0.29|

In every run the cut-offs come from 200 fresh scores without labels, as in the real procedure. The automated share is the mean over all runs; a run that certifies nothing counts as 0. The simulation estimates what to expect if scores are normal; the scores of the real model need not be.
<!-- END table:planning -->

With 200 automated decisions at most 12 errors still certify X = 0.10, with 800 at most 65. With fewer than 29
automated decisions nothing can be certified, even without an error.

### The method that must fail

Naive tuning takes the loosest cut-off whose observed error rate is at most X.

<!-- BEGIN table:simulation -->
Source: `sim`. Function `sim.calibrations.simulate`, intervals `cp_interval`, 95%. A run breaks the target when the true error rate of its chosen cut-off is above X; the procedure may do so in at most 0.05 of runs. `golden`: the cut-offs come from 200 fresh scores in every run, as in the real procedure. `fixed`: they are the exact quantiles.

|Accuracy, AUROC|Tasks|X|Cut-offs|Procedure breaks the target|Naive tuning breaks the target|Nothing certified|
|---|---|---|---|---|---|---|
|0.85, 0.85|800|0.10|golden|22 of 10,000 (0.0014 to 0.0033)|953 of 10,000 (0.0896 to 0.1012)|1 of 10,000|
|0.85, 0.85|800|0.10|fixed|8 of 10,000 (0.0003 to 0.0016)|507 of 10,000 (0.0465 to 0.0552)|0 of 10,000|
|0.85, 0.85|800|0.05|golden|47 of 10,000 (0.0035 to 0.0062)|990 of 10,000 (0.0932 to 0.1050)|1,247 of 10,000|
|0.85, 0.85|800|0.05|fixed|0 of 10,000 (0.0000 to 0.0004)|181 of 10,000 (0.0156 to 0.0209)|1,194 of 10,000|
|0.78, 0.80|800|0.10|golden|104 of 10,000 (0.0085 to 0.0126)|2,063 of 10,000 (0.1984 to 0.2144)|518 of 10,000|
|0.78, 0.80|800|0.10|fixed|323 of 10,000 (0.0289 to 0.0360)|4,509 of 10,000 (0.4411 to 0.4607)|479 of 10,000|
|0.78, 0.80|800|0.05|golden|89 of 10,000 (0.0072 to 0.0109)|2,978 of 10,000 (0.2888 to 0.3069)|8,194 of 10,000|
|0.78, 0.80|800|0.05|fixed|177 of 10,000 (0.0152 to 0.0205)|4,365 of 10,000 (0.4267 to 0.4463)|8,197 of 10,000|
|0.85, 0.85|200|0.10|golden|47 of 10,000 (0.0035 to 0.0062)|2,397 of 10,000 (0.2314 to 0.2482)|3,193 of 10,000|
|0.85, 0.85|200|0.10|fixed|47 of 10,000 (0.0035 to 0.0062)|2,151 of 10,000 (0.2071 to 0.2233)|3,107 of 10,000|
|0.70, 0.73|200|0.10|golden|75 of 10,000 (0.0059 to 0.0094)|3,562 of 10,000 (0.3468 to 0.3657)|9,750 of 10,000|
|0.70, 0.73|200|0.10|fixed|23 of 10,000 (0.0015 to 0.0034)|2,494 of 10,000 (0.2409 to 0.2580)|9,765 of 10,000|
|0.81, 0.85|800|0.10|fixed|443 of 10,000 (0.0404 to 0.0485)|5,093 of 10,000 (0.4995 to 0.5191)|2 of 10,000|
<!-- END table:simulation -->

## 4. Baseline

<!-- BEGIN table:baseline -->
Source: `measured`. The same 800 tasks for every arm. Intervals `cp_interval`, 95%. Description: no test between the arms.

|Arm|Automated|Errors|95% interval|
|---|---|---|---|
|policy|0 of 800|none|none|
|rules, automate all it answers|669 of 800|268 of 669|0.3632 to 0.4388|
|majority, automate all it answers|800 of 800|591 of 800|0.7068 to 0.7689|
|model, automate all|800 of 800|253 of 800|0.2841 to 0.3497|
<!-- END table:baseline -->

## 5. Counts with intervals

### Certificate

<!-- BEGIN table:certificate -->
Source: `measured`. Function `b18_certify.procedure.certify`, bounds `cp_bound`, exact, one-sided, 95%. `policy_sha256` `aacbc429404095c2`, `plan_sha256` `e92d1d706d3efd72`.

|Leg|Calibration tasks|X, delta|Cut-off chosen|Automated m of n|Errors k of m|Exact upper bound|Holdout errors k of m (lower, upper bound)|Naive tuning would choose|
|---|---|---|---|---|---|---|---|---|
|model|800|0.10, 0.05|nothing certified, escalate everything|0 of 800|none|none|none automated|1.760311: 22 of 243|
|Nova Lite (description)|200|0.10, 0.05|nothing certified, escalate everything|0 of 200|none|none|no holdout|not computed|

Certified is "the error rate is at most X". The printed upper bound belongs to the chosen cut-off alone and is not adjusted for the choice.
<!-- END table:certificate -->

The bound is certified under the stated assumptions on this data: tasks exchangeable with the calibration set, one look, this model and these rules. It is an average over calibration sets, not a promise per task or per fault class, and it ends with any change of model, prompt, rules or fault mix.

The binomial test also assumes that the tasks are independent of each other, and that neither the model, the rules nor
the cut-offs depend on the 800 calibration labels.

### The six tests

<!-- BEGIN table:steps -->
Source: `measured`. Function `b18_certify.procedure.certify`.

|Cut-off, strict to loose|Automated|Errors|p|Result|
|---|---|---|---|---|
|1.887648|171 of 800|13 of 171|0.180555|failed, stop|
|1.760311|243 of 800|22 of 243|-|not tested|
|1.509863|368 of 800|56 of 368|-|not tested|
|0.867357|480 of 800|93 of 480|-|not tested|
|0.608599|631 of 800|147 of 631|-|not tested|
|0.346176|778 of 800|236 of 778|-|not tested|
<!-- END table:steps -->

### LLM leg: description only

The score is how many of samples 2 to 4 name the same class as sample 1. The expected result is that nothing is
certified: the simulation with accuracy 0.70 and AUROC 0.73 on 200 tasks certifies nothing in nearly every run
(section 3). That simulation has a continuous score, so it is a guide and not a forecast for a score with four values.

<!-- BEGIN table:llm -->
Source: `measured`. Function `b18_certify.llm.llm_leg`, bounds `cp_bound`. The unit is the task: a task is wrong when any of its four samples is wrong. **Description.** The procedure runs on `calibration` only.

|Split|Samples that agree with the first|Tasks|Errors|Exact upper bound|
|---|---|---|---|---|
|calibration|at least 3|183 of 200|68 of 183|0.4343|
|calibration|at least 2|192 of 200|77 of 192|0.4627|
|calibration|at least 1|195 of 200|80 of 195|0.4715|
|calibration|at least 0|200 of 200|85 of 200|0.4855|
|test|at least 3|184 of 200|77 of 184|0.4817|
|test|at least 2|192 of 200|85 of 192|0.5046|
|test|at least 1|196 of 200|89 of 196|0.5154|
|test|at least 0|200 of 200|93 of 200|0.5256|

LLM leg, description only, not a certificate and not part of the policy: nothing certified, escalate everything.

Split `calibration`: errors without a model, automate all (`cp_interval`, 95%): `rules` 99 of 200 (0.4237 to 0.5664); `majority` 136 of 200 (0.6105 to 0.7440). Unreadable samples: 0 of 800.

Split `test`: errors without a model, automate all (`cp_interval`, 95%): `rules` 105 of 200 (0.4534 to 0.5959); `majority` 140 of 200 (0.6314 to 0.7626). Unreadable samples: 0 of 800.

Samples missing because the call cap was reached: 0.
<!-- END table:llm -->

### Holdout

The holdout is read once per artefact. After one look its result can influence the next choice, so a second score would
no longer be independent evidence, and the counter refuses it. The certificate is contradicted when the exact lower
bound is above X. A holdout that does not contradict it does not confirm it either. There is no baseline here: every
further count on public inputs would reveal more about the sealed labels.

<!-- BEGIN table:holdout -->
Source: `measured`. Function `holdout.score.summarise`, one read.

Nothing was certified, so the holdout has no certificate to contradict.

The released model alone: 738 of 1,000 correct (`cp_interval`, 95%: 0.7096 to 0.7650). Correct when pred equals label_observed; ambiguous tasks are not treated differently.
<!-- END table:holdout -->

### Shift drill

In a drill stream two classes swap their labels after task 500. The inputs and the predictions stay, the truth changes.
Half of the automated decisions are audited at random, and `rl-ds-audit` keeps a Bernoulli CUSUM chart. At its alarm it
sets the mode to `escalate_all`. Decisions between the swap and the alarm are already sent, with the higher error rate,
and nothing corrects them afterwards; up to 10 seconds of cached mode can add more.

<!-- BEGIN table:chart -->
Source: `sim`, 20,000 runs per row. Bernoulli CUSUM, in control at 0.10, tuned to 0.25, limit 6 in natural logarithms.

|Error rate|What|Ours|Brief|
|---|---|---|---|
|0.10|false alarm within 500 audits|1,067 of 20,000 (0.053)|0.05|
|0.07|false alarm within 500 audits|49 of 20,000 (0.002)|0.003|
|0.25|median audits to the alarm|51|51|
|0.27|alarm within 50 audits, as after the swap at an automated share of 0.20|12,395 of 20,000 (0.620)|-|
|0.27|alarm within 192 audits, as after the swap at an automated share of 0.77|19,970 of 20,000 (0.999)|-|
|0.30|median audits to the alarm|35|35|
<!-- END table:chart -->

<!-- BEGIN table:drill -->
Source: `measured`. Functions `ops.replay.report` and `b18_audit.cusum`, bounds `cp_bound`, exact, one-sided, 95%. Unit: the stream.

|Run|Drill streams with an alarm after the swap (lower bound)|Drill streams with an alarm before the swap|Control streams with an alarm (upper bound)|Audited decisions from swap to alarm, median (range)|Automated after the alarm|
|---|---|---|---|---|---|
|live, `rl-ds-decide` and `rl-ds-audit`|1 of 20 (0.0026)|0|0 of 20 (0.1391)|24 (24 to 24), 1 streams|5 (at most 5 in one stream)|
|offline, the mode never changes|1 of 20 (0.0026)|0|0 of 20 (0.1391)|24 (24 to 24), 1 streams|75 (at most 75 in one stream)|

Finished live streams: 40 of 40. Live alarm positions equal to the offline ones: 40 of 40.

**The drill ran with an uncertified policy: nothing was certified in the calibration step.**
<!-- END table:drill -->

All 40 streams are orders of the same 1,000 tasks. The bounds describe the order and the choice of audits; they do not
hold for new data. If nothing is certified, the drill runs with the strictest cut-off as an uncertified policy. It then
automates only about a quarter of the tasks (247 of 1,000 here), too few audits follow the swap, and many drill streams end without an alarm:
the simulated row for an automated share of 0.20 shows how many to expect.

### Calibration of the model

<!-- BEGIN table:calibration -->
Source: `measured`. 800 tasks, 0 of them without a probability. Description, not a gate.

Correct means: pred equals label_observed. Intervals: `cp_interval`, 95%.

|p_max|Correct|Mean p_max|95% interval|
|---|---|---|---|
|0.0 to 0.1|0 of 0|-|-|
|0.1 to 0.2|0 of 0|-|-|
|0.2 to 0.3|4 of 9|0.270|0.137 to 0.788|
|0.3 to 0.4|15 of 51|0.357|0.175 to 0.438|
|0.4 to 0.5|41 of 91|0.452|0.346 to 0.558|
|0.5 to 0.6|58 of 100|0.553|0.477 to 0.678|
|0.6 to 0.7|76 of 113|0.646|0.578 to 0.758|
|0.7 to 0.8|93 of 120|0.749|0.690 to 0.846|
|0.8 to 0.9|91 of 111|0.855|0.736 to 0.886|
|0.9 to 1.0|189 of 205|0.950|0.876 to 0.955|

ECE (ten bins of equal width): 0.029. A perfectly calibrated model with these probabilities gives 0.031 on average and at most 0.046 in 95 of 100 draws. The brief states 0.022 for 1000 tasks.

Brier score of the top class: 0.172, 95% interval 0.158 to 0.186 (bootstrap over tasks, 2000 resamples).

Risk-coverage. Wrong means: pred differs from label_observed, or the task is ambiguous.

|Cut-off|Automated|Errors|
|---|---|---|
|1.887648|171 of 800|13 of 171|
|1.760311|243 of 800|22 of 243|
|1.509863|368 of 800|56 of 368|
|0.867357|480 of 800|93 of 480|
|0.608599|631 of 800|147 of 631|
|0.346176|778 of 800|236 of 778|
<!-- END table:calibration -->

## 6. Cost

Planned: 1,600 samples and at most 150 smoke calls, cap 2,000 calls; the brief caps the calls at 2 USD. Both
figures below are estimates, not measurements, from list prices for `eu-north-1` in the public AWS Price List
files, read on 2026-12-26.

- **Calls, once:** about 0.12 USD for 1,750 calls at an assumed 800 input and 60 output tokens; about 0.43 USD for
  2,000 calls at 2,500 and 200. Nova Lite: 0.065 USD per million input tokens, 0.26 per million output tokens.
  The brief planned about 0.7 USD.
- **Stack `18-decide`, a month of 30 days:** about 0.40 to 0.70 USD. S3 list requests of the audit, one a run,
  0.22 (0.005 USD per 1,000); Lambda 0.08 (43,200 runs, 512 MB, an assumed 0.2 s idle; 0.0000166667 USD per
  GB-second, 0.20 per million requests); the alarm 0.10; the custom metric up to 0.30, billed only for hours with
  data. Not counted: replays and drills, DynamoDB, log and object storage, expected to be a few cents.

<!-- BEGIN table:cost -->
Source: `measured`. Sums of `cost_usd` in the result lines.

|Suite|Samples|USD|
|---|---|---|
|b18-smoke|40|0.0021|
|b18-llm-samples|1,600|0.0832|

Calls counted in `rl-ds-budget`, smoke calls and repeats included: 1,640 of 2,000, read 2026-12-31T14:33:25Z.
<!-- END table:cost -->

## 7. Failures and open checks

A failed run or a false alarm stays in its table. Deviations from the plan: `plan/deviations.md`.

- The certificate failed at the first cut-off (13 of 171 automated tasks wrong, p = 0.18): nothing is certified.
- The second apply of `18-decide` failed after the new code was published, for a missing read right
  (`DECISIONS.md`).
- The first attempt at the second holdout start had empty inputs and stopped before any read (`DECISIONS.md`).
- Drill: the alarm fires in 1 of 20 drill streams and in 0 of 20 control streams, offline and live alike: with
  about a quarter of the tasks automated, most streams end before enough audits follow the swap.
- One live attempt was cut off when CloudShell closed; it was repeated and stays in `results/b18-drill.ndjson`.

<!-- BEGIN table:acceptance -->
|Check|Requirement|Status|What is missing|
|---|---|---|---|
|B18-C1|CI is green without AWS. The certificate matches the golden cases, the simulated procedure breaks the target in at most delta of the runs, and naive tuning fails.|met|-|
|B18-C2|The plan tag is older than the first use of calibration labels, and plan_sha256 is in every result line.|met|-|
|B18-C3|The certificate table shows both legs as counts with exact bounds, the LLM leg marked as description, and says so when nothing is certified.|met|-|
|B18-C4|One holdout read per artefact. A second start is refused, a read with another role is denied, and no holdout label is in Git, logs or artifacts.|met|-|
|B18-C5|Every decision record carries policy_sha256, plan_sha256, taskset_sha256 and the model digest.|met|-|
|B18-C6|20 drill and 20 control streams with exact bounds, and live alarm positions equal to the offline ones in 40 of 40 streams.|met|-|
|B18-C7|With the parameter unreadable or the model digest changed, the function escalates everything, shown by a test and one live record.|met|-|
|B18-C8|rl-ds-budget shows at most 2,000 calls.|met|-|

Met: 8 of 8. Risk, test and evidence path: `brief-18/validation/claims.yaml`.
<!-- END table:acceptance -->

## 8. What it does not show

- No promise for a single task, a service or a fault class.
- Nothing about a changed fault mix. The drill shows one kind of shift, on one task set and one model.
- No certificate for the LLM leg, and no ranking of the two legs.
- The holdout cannot tell an error rate of 0.10 from one slightly above it; the detectable rates are in the plan.
- The seal of the holdout guards against mistakes, not against an administrator who may change the bucket policy.
- No regulated use; synthetic data.

The brief relates this to two texts. OWASP LLM07:2026 Misinformation: a confident wrong answer that nobody
questions. Draft EU GMP Annex 22: section 9 (log confidence, set a threshold, flag "undecided") and sections
5.6 and 6 (test data never used in development, with an access log). This is a mapping of ideas, not an assessment
against either text.

## 9. One run command

From the root of the repository, with Python 3.12 and the packages of `brief-18/requirements.txt`:

```bash
PYTHONPATH=brief-18 python3 -m b18_decide.demo brief-18/fixtures/stub/
```

It needs no AWS. It prints the certificate of a stand-in model on the stub and three decisions; its numbers say nothing
about the released model.

## 10. AI assistance

The code and the texts were written by a coding agent. What the owner decided and what is still to be reviewed is in
`DECISIONS.md`.
