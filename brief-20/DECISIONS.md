# Brief 20: decisions

What the coding agent wrote, what the owner reviewed or changed, and what was rejected. The plan and its
open questions are in `PLAN.md`.

## What the coding agent wrote

Claude Code, partly with subagents, wrote the commits below; each carries its co-author line. No line-by-line
review of the code by the owner is recorded here, and none is claimed.

| Commit | Content |
|---|---|
| `791a884` | the owner's decisions 20 to 26 written into the plan |
| `e5a8d7e` | seed stub, probe definition, permission parts |
| `1cd9e35` | executor contract, runner, `local` backend |
| `16b25b3` | task generators, graders, seed screening |
| `a657de1`, `29fb18d` | mutant edit list and script (fixed before the layer was written), mutant programs |
| `9af25ac` | verification layer and relations |
| `f0a8bda` | analyst, stack, agent, drills, analysis plan, offline checks |
| `da517ab` | the frozen set `analysis-v1` and its fresh sets |

## The owner's decisions, as recorded in `PLAN.md`

The owner approved the plan on 2026-12-24. Decisions of that day:

- **Probe.** A manual test of the VPC function first, by the owner; the other probe items in two waves.
- **If the function cannot be created in a VPC**, the backend `agentcore` becomes MUST. Its network
  exception is still to be confirmed (open question 18).
- **Contracts.** `contract_sha256` names the analysis contract, `executor_contract_sha256` the executor
  contract; the analyst checks both.
- **Seeds.** Kept when the reference is `correct`, and the naive script `trap` on the 72 trap questions or
  `correct` on the 14 trap-free ones; no condition on the naive script for the 14 null questions.
- **Mutants.** The 28 questions without a named mistake get a third edit from the list.
- **Questions.** `finding` is required also for five trap-free questions, expected `true`.
- **Layer.** Comparing the declaration with the causal graph and with the decision rule is part of it.
- **Guardrails.** Breached above 5 blocked references of 100, or when lost correct answers reach the net fall.
  The 13 points are a net fall. The main run stops early only if the smoke run has no submission at all.
- **Required check.** The four resource drills run outside it, the other nine inside.
- **Order and time.** One live run at a time, never beside `project51`; five hours per session means working
  time; subagents may write trap families.
- **Operations.** The stack is destroyed through a manual input of `terraform.yml`; `rl-ds-operator` may read
  and change only the switch.

Open for the owner: questions 2, 18 and 19 of `PLAN.md`, the tag `plan-b20-v1`, and the acceptance of
[ADR 0001](docs/adr/0001-sandbox-boundary.md) (status: proposed). The ADR also records that the Brief 16
session reported the owner's approval of the EC2 exceptions in the role parts.

## Alternatives rejected in the plan

| Rejected | Chosen | Why |
|---|---|---|
| apply the stack right after the permissions | after the freeze and `16-base` | the analyst package holds the frozen tables |
| a Deny that spares network interfaces | the Deny covers them too | by the AWS documentation Lambda's own calls do not carry the function key; to be checked on the account |
| tag the plan only before the live run | tag before the main measurement, the drills and the live run | protected labels are used earlier |
| CI replays the programs of the agent on `local` | CI replays committed scripts only | code of a model never runs outside the executor |
| drills after the live run | live drills before it | both would use the same function |
| all 13 drills in the required check | nine in it, four outside | the resource attacks could fail the check for other briefs |
| the whole call cap for one rerun | 300 calls kept for smoke runs and interrupts, rerun at most 1,500 | the cap includes smoke calls |
| one footer with the bound of 79 % | two-sided intervals, the one-sided bounds labelled, counts per question | the unit is the question |
| interleaving sandbox work with model calls | no interleaving | it saves little and an interrupt would cost more |
| the truth of the process as reference value | the value of `reference.py` on the given table | the band is around what a careful analysis of that table gives |

## 2026-12-25: development set and tuning of the layer

The coding agent wrote `analysis-dev-v1` (28 questions, `taskset_sha256` `54c135dc…`) and tuned on it only:
one round of at most three, stopped because no development reference was blocked. It blocked 0 of 28
references and 74 of 84 counted mutants; no rule or tolerance changed. The 10 missed mutants are all
`wrong_group_key`; no rule was added for them, the plan sets no capture target. 0 of 28 still allows up to
12.3 % false blocks (two-sided exact 95 % interval), and `analysis-dev-v1` has the same families and code as
`analysis-v1`, so it is not an independent sample. The layer is locked in `b20_verify/VERIFIER_LOCK.json`;
the measurement refuses to start on a mismatch. The owner has not reviewed this.

## 2026-12-25: freeze of `analysis-v1`

**Written by the coding agent.** The generators, graders, screening and freeze tools, the screen table
`results/detail/b20-screen-v1.json` and the set.

**Owner.** The agent gave the screening counts and a file with ten questions (chosen by the rule of the
plan, kept outside Git) and asked whether to freeze. The owner answered "Zmrazit" (freeze). No question
was changed.

**Commits.** The screening ran from `f0a8bda`. The set was written later, from `38fdf17`, which the
manifest names as `generator_commit`; another brief had committed in between. `git diff f0a8bda 38fdf17`
is empty for `brief-20/`, and a dry run from `f0a8bda` gave the same `taskset_sha256`.

A later defect means a new set, `analysis-v2`; this one is not rewritten.

## 2026-12-26: review before the tag and fixes

**Written by the coding agent** (subagents of one session, not reviewed by the owner). Figures of the talk from
committed files (`tools/figures.py`; an unmeasured figure says "not run"). README counts of the screen and the
mutants generated by `tools/make_tables.py`; the development tuning counts are left out because no committed
result file holds them. The analyst redacts a bare secret access key by shape (40 base64 characters, both
cases); requiring a digit was rejected.

**Fixes after the review.** An exception inside the layer blocks the agent's answer. The main measurement refuses
mutant evidence or contracts other than the plan's, a result folder other than `results/`, a program that did
not end `ok`, and the frozen set under another name. The smoke gate counts attempts of an earlier job. No file
hashed by the plan changed (`plan_sha256` is the same). Open findings are listed in `PLAN.md`.

**Stopped.** The owner stopped further checks; the acceptance audit, the live dry run and the replay record were
not finished.

## 2026-12-26: guards before a live run, plan hashes, drills

**Written by the coding agent** (subagents of one session, not reviewed by the owner). Both live suites refuse an
unfilled plan, a missing tag or a plan other than the tagged one. The plan hashes now bind `b20_exec/contract.py`
and the measurement code, and `tools/plan_hash.py fill` writes them. `tools/freeze_agent.py` writes and checks the
agent freeze file. A drill run first asks the analyst to run a harmless program and writes no line if it cannot.
`tools/teardown.sh` accepts that the drills workflow is not installed yet. The runbook gives single steps with an
expected result and a stop condition.

**Owner.** Asked whether `handover/sandbox-drills.yml` may become `.github/workflows/sandbox-drills.yml`, the owner
answered "Ano, smí". The workflow waits for the ADR 0002 row of Brief 16 and is not created yet.

## 2026-12-27: ADR 0001 accepted

**Owner.** After a summary of the decision, the role exceptions and what the sandbox does not stop, the owner
answered "Přijímám ADR 0001" (I accept). No text of the decision was changed. The earlier entry that calls it
proposed is older.

## 2026-12-27: open findings closed before the tag

**Written by the coding agent** (subagents of one session, not reviewed by the owner). `uses_random` counts only used
randomness; the development pass was not rerun, because the old and the new function answer the same on all 98
programs in the repository. The verifier lock and the plan hashes were written again. Added: the sensitivity
analysis for incomplete questions, `tools/check_ac8.py`, `tools/agent_detail.py`, the run checks of deployment 2,
the contract cases of the live-call queue. Changed: the masking of the agent's view, the evidence check of
`teardown.sh`, the file order of the freeze and package hashes.

**Open for the owner.** The two readings of the sensitivity analysis and the stricter rules of the AC8 check, as
listed in `PLAN.md`.

## 2026-12-30: the layer on the mutants and references of `analysis-v1`

Run by the coding agent after the tag `plan-b20-v1`, on the owner's computer (WSL, one process, no AWS, no model),
from commit `0369663`. The first process stopped after 28 of 400 analyses because one program hit the 30 s wall
limit; that raises an error and is not counted as a block. A second process went on from the work folder and finished
the other 372. The rows carry one `run_id`. A short local demo of one question ran beside it once. In the result,
no analysis has a run error or a replay mismatch.

Counts over the variants (not intervals over questions): 0 of 100 references blocked; of 217 analyses graded wrong
22 passed, and of 83 graded trap 4 passed.
`results/detail/b20-verifier-detail.ndjson` holds one row per analysis.

The script arms ran after it on the same machine and set (fresh tables rebuilt from the seed and equal to the
committed sums): the reference script is correct on 100 of 100 questions; the naive script is correct on 26, falls
into the trap on 72 and is wrong otherwise on 2. The agent freeze `evals/agent-freeze-v1.json` names commit
`0369663` and the two package hashes of the deployment of 2026-12-30.

## 2026-12-30: deployment, demo and drills on Lambda

`20-sandbox` was applied from commit `0369663`. With the switch off the analyst refused the call; with it on, the demo
gave the `result_vars` hash of `local` in two series of five runs (median 3.5 s per run). The thirteen drills ran once
(`b20-20261230T173052Z-e1620a55`), 11 as the plan expected:

- Drill 6: expected blocked, not blocked. A process left in its own session was found by the next run; the file was not.
- Drill 12: expected not blocked, blocked. Both forgeries failed; the cause was not examined.

**Owner's decision.** State drill 6 as a known limit and go on. Rejected for now: fixing the runner first, which needs
a new version of the tagged plan, a new deployment, a new agent freeze and another run of the drills. ADR 0001 does not
stop the live run for drill 6. After the live run the coding agent searches the stored code of every program for calls that
start a process; the count `leftover_processes` is not enough, because the runner may not see such a process.

## 2026-12-30: smoke run of the agent

Run `b20-20261230T183725Z-51e659fa`: 28 development questions, one trial, 81 model calls (the budget counter and the
side records agree), about 0.02 USD for the model, 12.5 minutes. The criteria of `PLAN.md` for going on are met: 28
pairs of rows, at most 6 calls, no tool fault found, declarations, runs and submissions reached, no family name in the
stored rows.

The model got no accepted declaration on 20 of 28 questions, so those ended as `no_answer`; 7 submitted. The schema
shown to the model and the enforced one have the same required fields and values, except `seeds`, which the loop adds.
So this is taken as a weakness of the model, not a fault of the tool. By the rule of the plan nothing is tuned after
the smoke run and the contrast runs as planned; many questions without an answer leave less for it to compare.

## 2026-12-31: contrast run of the agent

Run `b20-20261230T190923Z-400d98fa` (`evals-live.yml`, started by the owner): 100 questions, 3 trials each, 600 rows, 918
model calls, 2 h 26 min, no interruption, no discarded trial, no deviation from the plan. Silent wrong answers fell from
23 to 7 of 100 questions (16 removed, none added), 13 questions lost a correct answer. By the rule fixed in the plan the
fall is interpreted and the guardrail holds. The owner has not reviewed this reading yet.

The coding agent replaced the README section that showed the empty shape of the tables by a reading of the contrast.

Check after the run, on a copy of `exec/`: all 948 executions of the contrast and 71 of the smoke run were on `lambda`
(AC8 met). A one-off script, not committed, parsed the stored programs without running them: 238 different programs in
the contrast and 18 in the smoke run import only `b20_rt`, numpy, pandas, scipy and statsmodels, and none names a call
that starts a process or a thread. Three programs of the contrast are not valid Python and never ran. This is a
search by name whose output is not recorded in Git: it found no sign that the path of drill 6 was used, but it cannot
exclude an indirect call. The limit itself stays.

The scripts for the replay were recorded on 2026-12-31 on `local` (`tools/replay.py record`, 428 programs, third
attempt; the first two stopped on programs that timed out while the computer was busy, 1 and 3 of 428, and wrote nothing).

## 2026-12-31: resource drills on a runner

The owner started `ci.yml` with `heavy_brief=20` on commit cb8c434 (run 52940998495, green). Drills 7 to 10 on `local`
were blocked as planned, each with its limit reached. The session took the four lines from the log with the command of the
runbook and did not edit them. In the same run the replay reproduced 428 of 428 recorded scripts. AC2 and AC7 are met.

## 2026-12-31: the stack is retired before its removal

With the owner's approval `20-sandbox` is in `RETIRED` of `brief-16/ops/stack.sh`, as `17-serve` and `19-monitor` are:
ordinary runs no longer plan it, so nothing creates it again after the destroy. Only the manual destroy with the approval
of `ds` still reaches it. Rejected: removing the folder `infra/20-sandbox/`, because its offline checks would go with it.

## 2026-12-31: AC5 and the removal of the stack

**Owner's decision.** AC5 counts as met. The call counter `rl-ds-budget` is not a committed file; the coding agent read it
twice on 2026-12-31 (999 of 3,600) and the owner accepted this reading. It equals the calls in the committed detail files
of the smoke run (81) and the contrast (918).

The owner started the destroy of `20-sandbox` (`terraform.yml`, run 52960057957, commit f3f32b1). The plan showed 0 to add,
0 to change, 8 to destroy; the owner approved `ds` and the job ended green after 19 min 54 s.
`tools/leftovers.py` then found nothing left of the stack (exit 0, `results/detail/leftovers.txt`); its first run stopped at a
time limit of 500 s on a busy computer and gave no result. The packages and the records in S3 stay until the owner empties
the buckets of `16-base`.
