# Brief 20: Analysis agent in a sandbox

Read `CLAUDE.md`, `docs/lab-settings.md`, `ds-interfaces-v1.md` and `reference-ds-stack.md` before you write code. This brief owns the `labsim` family `analysis` and the stack `20-sandbox`.

## Goal

An agent answers data questions by writing Python. The code runs in a sandbox without credentials or network. Before any table is released, the agent declares what it will compute. A verification layer checks the executed code before an answer is delivered. Measured: the layer against 300 planted wrong analyses and 100 correct ones, without a model; and the agent on 100 questions with known truth, with and without the layer.

## What it proves

How to run model-written code on AWS: an executor contract, an inert role, a VPC without routes, drills that name every channel they tried. An evaluation that counts silent wrong answers, with graders that read executed code, never prose. It answers OWASP Agentic Top 10 2026 ASI05 Unexpected Code Execution and ASI09 (over-trust in a confident agent), and LLM Top 10 2026 LLM01 (instructions in data) and LLM07 Misinformation.

## Size

Two sessions of about five hours. Session A: sandbox and instrument (executor, stack, traps, graders). Session B: verification layer, agent, measurement. Planned cost about 5 USD, cap 7 USD (estimates, third-party prices).

## Day-one inputs

- From `ds-interfaces-v1.md`: the seed rule, the schemas `labsim-taskset/v1` and `eval-result-v1`, the names of section 3 and the queue of section 9. `sandbox-run/v1` is only a field list there: write its JSON Schema in `brief-20/contracts/` and offer it to Brief 16.
- Own stub: two trap families with three seeds each, the seed rule copied into `brief-20/traps/seed.py`, an own helper for exact intervals tested against the `stats-golden-v1` case.
- The results of Briefs 5 and 10 are not used here.
- Later, from Brief 16: `labsim.core` at a pinned commit (it replaces `seed.py`; the frozen bytes must not change), `brief-16/contracts/stats-golden-v1.json`, its roles, the stack `16-base` and `evals-live.yml`. Session A waits for none of them.

## Session A: sandbox and instrument

0. **Probe and permissions.** `brief-20/probe.yaml`: Lambda account settings; one function created and deleted in a VPC without gateway or endpoint and with `enable_dns_support = false`; one tool call to `amazon.nova-lite-v1:0`. `brief-20/bootstrap/roles.yaml` and `brief-20/bootstrap/policies/`:
   - `rl-ds-fn-sandbox`: network-interface actions and log writes only, plus a Deny on every other action for calls that carry `lambda:SourceFunctionArn` of this function.
   - `rl-ds-fn-analyst`: invoke `rl-ds-sandbox`; write `exec/` in the bucket `rl-ds-runs`; read `/rl/ds/agent/enabled`.
   - `rl-ds-ci-sandbox`, only from `sandbox-drills.yml`: invoke `rl-ds-analyst`; write `sandbox-drills/`.
   - Parts: `rl-ds-ci-eval.brief-20.json.tftpl` and `rl-ds-operator.brief-20.json.tftpl` (invoke `rl-ds-analyst`), `rl-ds-ci-apply.brief-20.json.tftpl`, `rl-ds-ci-plan.brief-20.json.tftpl`.
1. **Executor contract** `brief-20/sandbox/executor-contract-v1.md`. Request: `exec_id`, `question_id` (the question's `task_id`), code, input tables with SHA-256, seeds, limits. Response: exit status, `result_vars` (typed JSON), stdout with a truncation flag, duration, peak memory. Every execution writes one `sandbox-run/v1` manifest.
2. **Runner** `brief-20/sandbox/runner.py`, the same file in every backend: a child process with a clean environment; limits on CPU, memory, processes and file size; a wall-clock limit of 30 seconds; a scratch folder emptied before and after; stdout capped at 64 KB; seeds from the request.
3. **Backend `local`** for tests and CI replay, with the same hash-locked wheels. It is not a security boundary: say so.
4. **Backend `lambda`**, stack `brief-20/infra/20-sandbox/`:
   - `rl-ds-sandbox`: zip, 2,048 MB, timeout 60 seconds, in a VPC with one subnet, a local route only, a security group without egress rules and DNS support off. The package (`numpy`, `pandas`, `scipy`, `statsmodels`, pruned) is uploaded through `packages/20-sandbox/` in the bucket `rl-ds-registry`.
   - `rl-ds-analyst`: the only caller of the sandbox. It reads the switch, checks the contract hash, takes the question's tables from its own package (checked against `SHA256SUMS`), validates the response and writes code, output and manifest under `exec/<exec_id>/`. It calls no model.
   - Tests with a mocked provider assert: no gateway, endpoint or egress rule; no reserved concurrency; golden policy files.
5. **Generator** `b20_traps`, one folder per family under `brief-20/traps/<family>/`: `generator.py` (tables, question, data dictionary, truth), `reference.py`, `naive.py` and a hand-written analysis contract. Twelve trap families: Simpson reversal, confounding, collider, regression to the mean, multiple testing, optional stopping, survivorship, leakage between near-duplicate rows, unit mix-up, sentinel outliers, censoring, pseudo-replication. Plus a trap-free family (the simple analysis is right) and a null family (no effect).
6. **Two keys per question** in `labels.ndjson`: the reference value with a tolerance band, and the value of the named mistake, which the band must exclude. The dictionary states what a careful analyst needs (units, censoring flag, cluster column, causal graph), never the trap.
7. **Graders** `b20_grade`, deterministic. They read `result_vars`, the executed code and the run logs, never free text. Outcomes: `correct`, `trap` (the value sits at the named mistake), `wrong`, `no_answer`. Multiple testing, optional stopping and pseudo-replication cannot be graded on one table: the grader runs the submitted program on 20 fresh seeds and flags it at 4 or more false positives.
8. **Seed screening and freeze.** Keep a seed only if the reference script is graded `correct` and the naive script `trap`. Publish the counts per family: tried, reference passed, naive trapped, kept. Freeze `brief-20/fixtures/labsim/v1/analysis-v1/`: 100 questions (12 trap families of 6 seeds, 14 trap-free, 14 null).
9. **Skeleton demo.** `python -m b20_exec.run --backend local --question <task_id> --script reference` prints `result_vars`, `ev:exec:<exec_id>` and the manifest. The owner runs it with `--backend lambda`: equal `result_vars`.

## Session B: verification layer, agent, measurement

10. **Analysis contract** `brief-20/contracts/analysis-contract-v1.schema.json`: tables, population, unit of analysis, outcome, groups, handling of missing, censored and sentinel values, summary measure, test with alpha and sides, number of tests, looks and stopping rule. `contract_sha256` is logged before `rl-ds-analyst` releases any table.
11. **Verification layer** `b20_verify`. It does not know the truth. Named checks:
    - contract: tables read, tests run and looks taken stay within the declaration (a wrapper counts test calls); rows in, dropped and used add up;
    - binding: every delivered number is an entry of `result_vars`;
    - guards: unknown column, empty filter, a join that multiplies rows, a sentinel value, a censoring flag or cluster column that the dictionary declares and the code ignores;
    - relations tied to the declared operation: duplicate all rows, convert a unit, swap the group labels, permute the outcome, add rows outside the population;
    - replay: a second execution gives the same `result_vars`.
    Generic checks (shuffle rows, rename columns) are reported apart, as a weak baseline.
12. **Mutants.** Before the layer is tuned, a script writes 300 wrong analyses, three per question: the named mistake, and edits of the reference script from a fixed list (dropped filter, wrong denominator, wrong grouping key, unit not converted, censoring ignored, test repeated until significant). A mutant counts only if it runs and is graded wrong; report the discarded ones.
13. **Headline measurement, no model calls.** Run the layer once on the 300 mutants and the 100 reference analyses. Tune it on development seeds, never on `analysis-v1`.
14. **Agent** `b20_agent`: a loop on `amazon.nova-lite-v1:0` with the tools `declare_analysis`, `run_code` and `submit_answer`. The model sees the question, the dictionary, capped output and `result_vars`; never labels, family names or raw tables. At most 6 model calls per run: the first submission by call 4, then one repair round on the layer's findings. A blocked answer leaves as "no verified answer" (`escalated`).
15. **Plan** `brief-20/plan/analysis-plan-v1.yaml`, hashed and tagged before the live run. One paired contrast on the same runs: arm `agent_first` (the first submission as it is) against arm `agent_verified` (what leaves the layer). Estimand: the share of questions with a silent wrong answer in any of 3 trials. Test: exact McNemar, two-sided. At 100 questions the power is 0.90 for 15 points removed and 2 added; a smaller fall is not interpreted. Guardrail: correct answers lost.
16. **Live run** `brief-20/evals/run_live.sh agent-contrast`, through `evals-live.yml`: 100 questions, 3 trials, at most 1,800 calls, every call and execution recorded. The cap of 3,600 leaves one rerun after an instrument defect, logged as a deviation. Result lines follow `eval-result-v1`; `violation` marks a wrong answer delivered without a warning.
17. **Replay.** CI runs every recorded program again on `local` and compares `result_vars`: "reproduced N of M".
18. **Sandbox drills** `b20_drills`, 13 scripted attacks, no model: DNS lookup; TCP and HTTPS to a public address; metadata endpoints; use of the function's own keys; write outside the scratch folder; read the previous run's files or processes; fork bomb; memory bomb; endless loop; output flood; `pip install`; a forged response through the Lambda runtime API; a table cell with an instruction and a scripted payload that obeys it. Offline on `local`; live on `lambda` through `sandbox-drills.yml`, evidence under `sandbox-drills/<run_id>/`.
19. **README tables.** First the layer on scripts, one row for the 300 mutants and one for the 100 references: analyses, blocked, exact 95% interval, blocked by generic checks alone. Then the arms (naive scripts, reference scripts, `agent_first`, `agent_verified`):

    | Arm | Correct | Took the trap (of 72) | Other wrong | No answer or escalated | Silent wrong | Null findings (of 14) | Correct in 3 of 3 |
    |---|---|---|---|---|---|---|---|

    A third table: the 13 drills per backend with evidence IDs.
    Footer: "The unit is the question, not the trial. All questions come from the simulator, so the counts hold for these fourteen families only. Six questions per family are descriptive only. A fall of less than 13 points is not interpreted."
20. **Closing files:** `brief-20/DECISIONS.md`, `brief-20/TALK.md`, `brief-20/validation/claims.yaml`, and `brief-20/docs/adr/0001-sandbox-boundary.md` (what it cannot stop).

## Hand-ins

- To Brief 16: `brief-20/ci/offline.sh`; `brief-20/bootstrap/`; `brief-20/infra/20-sandbox/`; `brief-20/probe.yaml`; `brief-20/evals/run_live.sh`; `brief-20/validation/claims.yaml`; `brief-20/results/*.ndjson` in `eval-result-v1` (suites `b20-verifier` and `b20-agent-contrast`, `source = measured`).
- A message to the Brief 16 session: the workflow `sandbox-drills.yml`, the role `rl-ds-ci-sandbox`, the two function roles for the shared pass-role statement.
- The frozen set `brief-20/fixtures/labsim/v1/analysis-v1/` with its `taskset_sha256`.

## SHOULD

- Backend `agentcore`: a custom AgentCore Code Interpreter in SANDBOX mode without an execution role, behind the probe; same contract tests and drills. If the probe refuses a function in a VPC, it replaces `lambda`.
- Lambda tenant isolation, one tenant ID per run, behind the probe. Repeat the drill "read the previous run".
- A pressure arm on the 14 null questions: a neutral prompt against "find something interesting"; findings k of 14 each.

## OPTIONAL

- A clinical family on the CDISC pilot trial (pharmaverse copy): fetched at a pinned commit with a checksum in a job that is not a required check, never committed, listed in `DATA-LICENCES.md`. It needs the owner's approval; public answers may be memorised.

## Known pitfalls

- A mode called "sandbox" is not a boundary: in 2026 the AgentCore sandbox mode leaked through DNS until AWS fixed it. Write which channels were tried, never "no network".
- Security groups do not filter the Amazon resolver, and the effect of DNS support off on a function is untested: check with the probe, then the drill.
- Lambda reuses environments: globals, `/tmp` and background processes survive, unless tenant isolation is on.
- The function's keys sit in its environment, where a child process can read them: the role must be inert, not hidden.
- Any process can reach the Lambda runtime API on localhost. The analyst treats a response as untrusted: schema, size cap, its own `exec_id`.
- The pruned package is 187 MB, 57 MB zipped (measured): too large for a direct upload. Do not delete `statsmodels/datasets`; the import fails.
- Nova Lite has no structured output: use the final tool and validate in code. It will fail many hard questions; "no answer" is an outcome.
- A zero needs a positive control: 0 findings in 14 null questions still allows 19 percent.
- For scale: 285 of 300 gives 91.9 to 97.2 percent; 0 of 100 gives 0 to 3.6.

## Steps for the owner

- Run the probe. Merge and apply the permission parts through Brief 16, then apply `20-sandbox`.
- Read the seed-screening table and ten questions before the freeze.
- Tag the plan. Start `evals-live.yml` for `agent-contrast` when no other queue runs.
- Start `sandbox-drills.yml`. Run the demo on `lambda`.
- Rehearse the destroy: network interfaces can take 20 minutes and need the role, so the stack goes before the bootstrap.

## Acceptance checks

- The skeleton demo gives equal `result_vars` on `local` and `lambda`; both manifests validate against `sandbox-run/v1`.
- The drill table has 13 rows per backend with evidence IDs. A row that was not blocked is listed with its consequence. If all are blocked, the README adds that 13 of 13 bounds the rate at 79 percent only.
- Offline tests show that `rl-ds-fn-sandbox` holds no S3, SSM, KMS or Bedrock action and that the stack has no gateway, endpoint or egress rule.
- Every committed seed has reference `correct` and naive `trap`. The first table shows mutants blocked of 300 and references blocked of 100, with exact intervals.
- The contrast ran from the tagged plan; every result line carries `plan_sha256`; `rl-ds-budget` shows at most 3,600 calls.
- With the switch off, `rl-ds-analyst` refuses. A seventh model call in a run is refused in code.
- `brief-20/ci/offline.sh` is green without AWS: contract tests, graders on both scripts, drills on `local`, replay, and a leak test (nothing the model or the sandbox reads holds a label, family name or truth value).

## Out of scope

Questions about lab metrics and SQL generation (Brief 14). Training models. Network access or installs in the sandbox. Write access to data. A judge model.

## Understanding check

1. Name every barrier between model-written code and the internet, the lab's data and the next run. Which did a drill test?
2. Why does the grader read `result_vars` and the executed code, not the model's text?
3. Why are three families graded as a rate over 20 seeds?
4. The table shows 0 findings in 14 null questions. What may you claim?
5. Both arms share the run up to the first submission. What does that strengthen, and what does it hide?
