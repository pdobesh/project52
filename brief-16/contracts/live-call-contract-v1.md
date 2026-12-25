# Live-call contract, version 1

How `brief-NN/evals/run_live.sh` calls the model. The rules of the queue are in `ds-interfaces-v1.md`,
section 9; this file gives the details. The code is `brief-16/evalqueue/`, the cases are in
`live-call-cases-v1.json`.

## Who does what

| Thing | Workflow `evals-live.yml` | `run_live.sh` with the module `evalqueue` |
|---|---|---|
| Lease | takes `bedrock-queue`, renews it every minute, releases it at the end, also after a failure | never takes or renews it; checks it before every call and stops when it is lost |
| Inputs | passes the environment below | takes `<suite>` and `--resume <run_id>` only |
| Budget | sets the cap of the brief | counts every call in `rl-ds-budget` before it is sent; a failed call stays counted |
| Rate | reads `/rl/ds/bedrock/rpm_cap` | one call at a time, `60 / rpm_cap` seconds from start to start; no automatic repeat in the SDK |
| Storage | the role may write under `runs/` only | one write-once object per finished attempt |
| Resume | passes the first `run_id` again | skips stored attempts; refuses another `plan_sha256`, `config_hash` or suite |
| End | shows code 75 as "start again" | returns one of the exit codes below |

The script supplies the tasks, the prompt and the grading. It never calls Bedrock itself. Only
`amazon.nova-lite-v1:0` in `eu-north-1` is accepted.

## Start

The workflow runs `bash evals/run_live.sh <suite> [--resume <run_id>]` in `brief-NN/`, with `brief-16/` on
`PYTHONPATH` and the packages of `brief-16/requirements.txt` and `brief-16/requirements-live.txt`. The script ends with the exit code of
`Queue.run`.

| Variable | Content |
|---|---|
| `EVALQ_RUN_ID` | `b<NN>-<YYYYMMDDTHHMMSSZ>-<8 hex>`; at a resume the first one |
| `EVALQ_BRIEF` | `16`, `17`, `18` or `20` |
| `EVALQ_HOLDER` | holder of the lease, one per job attempt |
| `EVALQ_CALL_CAP` | cap of the brief, over all its runs |
| `EVALQ_RUNS_BUCKET` | bucket of the results; never print it, it holds the account ID |
| `EVALQ_RUNS_PREFIX` | `runs/brief-<NN>/<run_id>/` |
| `EVALQ_DEADLINE` | UTC with `Z`: no call after it |
| `EVALQ_RPM_CAP` | calls per minute, 1 to 8 |

## Module

```python
from evalqueue import Attempt, ModelCallError, Queue, nova_lite_cost

queue = Queue.from_env(suite, resume, plan_sha256, config_hash, max_calls_per_attempt=1)
code = queue.run(attempts, handle, stop=None)
```

- `Attempt(task_id, trial_no, arms, payload)`: the smallest unit that a resume repeats. `payload` is for the
  script and is never stored; `payload["taskset_sha256"]` fills that field of the rows.
- `handle(attempt, call)` returns the rows of the attempt. `call(messages=..., system=...,
  inferenceConfig=..., toolConfig=..., additionalModelRequestFields=...)` returns the Converse response.
- A result row holds `arm`, `outcome`, `is_correct`, `violation`, `input_tokens`, `output_tokens`,
  `cost_usd` and `latency_ms`; `synthetic` and `taskset_sha256` are optional. The queue adds the rest.
- A row with `pred` is a `predictions-v1` row and holds `split`, `arm`, `pred`, `p` and `p_max`.
- `stop(all_rows)` is asked after every attempt, stored ones included, in the order of `attempts`. A resumed
  run therefore decides like an uninterrupted one.
- `ModelCallError` may be caught to call again: that is a new, counted call within `max_calls_per_attempt`.
  Not caught, it ends the run with code 1.
- `plan_sha256` is `None` only for a run that no plan protects.
- `Queue.save_detail(name, obj)` stores one JSON object under `detail/`, only in a suite named `probe`. A
  probe returns no rows.

Without AWS: `Queue(suite_id, FakeBackend(responses), plan_sha256, config_hash, max_calls_per_attempt)` with
`evalqueue.fake.FakeBackend`; `responses(request)` returns a response.

## Rules

1. An attempt is stored with all its rows or not at all: exactly one result row per arm. An answer that
   cannot be parsed is a wrong row, not a missing one.
2. The key of an attempt is `suite_id`, `task_id`, `trial_no` and its arms. The object is
   `attempts/<SHA-256 of the key>.ndjson`. One result line per `suite_id`, `task_id`, `arm` and `trial_no`.
3. Rows are checked against `eval-result-v1` and `predictions-v1` before they are written. No field for a
   prompt or an answer exists, and a row with an ARN or an account ID is refused.
4. An attempt starts only if all its announced calls fit into the time and calls of the job and into the cap
   of the brief. A job has 300 minutes and 2,400 calls.
5. An unfinished attempt stores nothing. A resume repeats it from its start; its first calls stay counted.
6. A call starts only if the lease is valid for another 90 seconds, longer than the longest call (70 seconds).
7. The run folder also holds `run.json` (suite, plan and configuration) and, after code 0, `finished.json`.
8. Messages are masked. For an unexpected error only its type and line are printed, because its text can
   hold an answer of the model.

## Exit codes

| Code | Meaning | Next |
|---|---|---|
| 0 | done, or stopped by the rule of the plan | download the results |
| 75 | time or calls of the job used up | start again with `resume_run_id` |
| 3 | the next attempt does not fit into the cap of the brief | ask the owner |
| 4 | the lease is lost or held by another job | look which job holds it, then resume |
| 2 | wrong input, plan, configuration, row or request | correct it first |
| 1 | failed call, AWS error or error in the script | check the log before you resume |

## Cases for every `ci/offline.sh`

```bash
PYTHONPATH=../brief-16 python -m evalqueue.contract
```

It needs the standard library only, no `boto3` and no `AWS_*` variable. Each case names its positive or
negative twin: lost lease, call over the cap, call over the attempt cap, resume without repeats, unfinished
attempt, attempt with two rows, other `plan_sha256` or `config_hash`, code 75.

## Results in Git

The owner runs `brief-16/tools/pull_results.py <prefix>`. It joins the objects in the order of their names, so
the lines are not in the order of the run: an analysis that needs the order takes it from the plan.
