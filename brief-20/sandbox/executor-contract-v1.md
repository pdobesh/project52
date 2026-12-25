# Executor contract, version 1

`executor_contract_sha256` is the SHA-256 of the bytes of this file (LF). Every change of the text
changes the hash and both Lambda packages. After the first deployment a change is a deviation recorded
in `DECISIONS.md`.

## 1. Purpose

One program, one set of tables, one execution, one manifest. The runner (`sandbox/runner.py`) and the
runtime (`sandbox/b20_rt.py`) are the same files on every backend.

The runner is **not** the security boundary. It guards against mistakes and runaway code. The boundary
against hostile code is the Lambda function: an inert role and a VPC without routes. The backend
`local` has no boundary at all and runs committed scripts only.

## 2. Request (`sandbox-request/v1`)

No other fields are accepted.

| Field | Required | Rule |
|---|---|---|
| `exec_id` | yes | 16 hex, random, made by the analyst or by `local` |
| `code` | yes | UTF-8, LF, 1 to 65,536 bytes |
| `tables` | yes | 1 to 8 entries: `name` (`^[a-z][a-z0-9_]{0,31}$`, unique), `csv`, `sha256`, `bytes`, `rows` |
| `seeds` | yes | 0 to 20 integers, 0 to 2^64-1 |
| `limits` | yes | every limit of section 4; a value may be lower than the default, never higher |
| `schema`, `question_id`, `executor_contract_sha256`, `code_sha256` | no | checked when present |

`csv` is ASCII text: comma, LF, a header, LF at the end, an empty field for a missing value. `sha256`
and `bytes` describe exactly those bytes. All tables together hold at most 5,000,000 bytes and the
serialised request at most 6,000,000 bytes. The analyst sends the five required fields only, so the
sandbox learns neither the question nor the table set.

## 3. Response (`sandbox-response/v1`)

At most 1,000,000 bytes. All fields are present, no others.

| Field | Rule |
|---|---|
| `schema`, `exec_id`, `code_sha256` | the caller compares the last two with what it sent |
| `exit_status` | section 6 |
| `exit_detail` | null, a code from a fixed list or the class name of an exception, never its text |
| `result_vars` | section 5; filled exactly when the status is `ok` |
| `run_log` | section 5; null when it was not written or is not valid |
| `stdout`, `stdout_truncated` | stdout and stderr in one stream, at most 65,536 bytes |
| `duration_ms`, `peak_memory_mb` | from the start of the subprocess to its end; memory of the main process |
| `python_version` | for example `3.12.3` |
| `leftover_processes` | processes that were still alive after the program and were killed |

## 4. Limits

| `limits` | Default and cap | Enforced by | What happens |
|---|---|---|---|
| `wall_s` | 30 | clock of the runner | process group killed, `timeout` |
| `cpu_s` | 30 | `RLIMIT_CPU`, per process | SIGXCPU, `timeout` |
| `memory_mb` | 1,536 | `RLIMIT_AS` (address space, not resident memory) | `MemoryError`, `memory` |
| `max_processes` | 16 more threads of the user, the program included | `RLIMIT_NPROC` over the count the kernel reports; the runner also stops over 32 descendants | fork fails, `error` |
| `file_mb` | 64, per file | `RLIMIT_FSIZE` | the write fails, `error` |
| `stdout_bytes` | 65,536 | reading the pipe | cut, flag set |
| `stdout_kill_bytes` | 1,048,576 | reading the pipe | killed, `output_limit` |

Fixed: no core file, 128 open files. The runner refuses to run as root. The total size of all files in
scratch is not limited.

## 5. Environment of the program

A program is one Python file. It runs in a fresh session with an environment built from nothing (no
`AWS_*`), the scratch folder as working directory, `PYTHONHASHSEED=0`, one BLAS thread and no standard
input. A clean environment does not hide the keys of a function: a program can read them from `/proc`.

It may import `numpy`, `pandas`, `scipy`, `statsmodels`, `math` and `b20_rt`. Other imports are
recorded, not blocked. The global generators of `random` and `numpy.random` are seeded from the first
seed.

| Call | Behaviour |
|---|---|
| `load_table(name)` | the table `in/<name>.csv` as a `DataFrame`; only an empty field is missing; unknown name is a `KeyError` |
| `emit(*, answer, finding=None, **values)` | exactly once; `answer` a number, `finding` a boolean, `n_used` an integer; a wrong call ends the run with `invalid_result` |
| `look(data=None, label="")` | records one look, returns `data` |
| `drop(df, mask, reason)` | returns `df` without the rows where `mask` is true and records the counts |
| `rng(i=0)` | `numpy.random.Generator(PCG64(seeds[i]))` |

**`result_vars`** is a flat object of at most 50 entries: name (`^[a-z][a-z0-9_]{0,63}$`) to number,
boolean or string of at most 200 characters. Numbers are rounded to 6 decimal places; NaN, infinity
and integers above 2^53 are errors.

**`run_log`** (`b20-run-log/v1`, at most 262,144 bytes, lists of at most 1,000 items):

| Field | Items |
|---|---|
| `tables_read` | `name`, `rows`, `columns`, `calls` |
| `drops` | `table`, `reason`, `rows_before`, `rows_dropped`, `rows_after` |
| `joins` | `rows_left`, `rows_right`, `rows_out` |
| `tests` | `fn`, `n_pvalues`, `n_obs`, `p_min` |
| `fits` | `fn`, `n_params`, `n_obs` |
| `corrections` | `method`, `n_pvalues` |
| `looks` | `label`, `rows` |
| `totals` | `tests`, `pvalues`, `fits`, `looks`, `rows_dropped` |
| `truncated`, `imports_outside_list`, `environment` | flag; names; versions of Python and the four libraries |

Recorded: the functions of `scipy.stats` `ttest_ind`, `ttest_rel`, `ttest_1samp`, `mannwhitneyu`,
`wilcoxon`, `ks_2samp`, `f_oneway`, `kruskal`, `chi2_contingency`, `fisher_exact`, `binomtest`,
`pearsonr`, `spearmanr`, `kendalltau`, `linregress`, `permutation_test`; of `statsmodels`
`proportions_ztest`, `ztest`, `ttest_ind`, `mcnemar`, `survdiff`, `multipletests`, and `fit` of OLS,
WLS, GLM, Logit, PHReg, MixedLM; `merge` and `join` of `pandas`. A call inside a recorded call is not
recorded. `statsmodels` is wrapped when the code names it.

## 6. Order of steps and `exit_status`

1. Check the request, the limits and every hash. A mismatch is `refused`; nothing runs.
2. Empty the scratch folder, write the tables, the program and the seeds.
3. Start the program with the limits set between fork and exec.
4. Read its output and watch the clock and the number of descendants.
5. Kill the process group and every process left behind.
6. Read `result.json` and `run_log.json`: regular files only, no links. Check them again.
7. Empty the scratch folder and answer.

The first row that applies gives the status:

| Condition | `exit_status` |
|---|---|
| the input was refused | `refused` |
| killed by the runner: clock; output; descendants | `timeout`; `output_limit`; `error` |
| SIGXCPU | `timeout` |
| SIGKILL not sent by the runner | `memory` |
| another signal | `error` |
| `MemoryError` | `memory` |
| wrong `emit` | `invalid_result` |
| another non-zero exit | `error` |
| exit 0 without a valid result | `invalid_result` |
| otherwise | `ok` |

## 7. Canonical form and hashes

`result_vars` and `run_log`: rounded to 6 places, `-0.0` is `0`, a whole value without decimal part,
sorted keys, separators `,` and `:`, ASCII, no NaN, one LF at the end; SHA-256 of those bytes
(`b20_exec/canon.py`). Two results agree when these bytes are equal; there is no tolerance. The
analysis contract has its own canonical form (`b20_exec/contract.py`).

## 8. Manifest (`sandbox-run/v1`)

Every execution writes one manifest, `contracts/sandbox-run-v1.schema.json`. `model_id` is null for a
script, and a manifest with a `model_id` cannot name the backend `local`. A refusal before an `exec_id`
exists is not an execution and writes nothing. When the sandbox does not answer, the caller writes the
manifest: function timeout `timeout`, out of memory `memory`, another function error `error`, an answer
that fails the check `invalid_result`.

## 9. Request to the analyst

`run_id`, `question_id`, `table_set_id`, `relation` (closed list, default `none`), `relation_index`,
`code`, `contract`, `contract_sha256`, `executor_contract_sha256`, `seeds`, `limits`, `model_id`,
`prompt_sha256`; with `relation = replay` also `replay_of` {`exec_id`, `result_vars_sha256`}. The
analyst refuses when the switch is not `true`, when a field is unknown, when either contract hash
differs, when the table set does not belong to the question or a table hash differs. It never returns
a table. Its answer adds `refusal_code` and `infra_error`: a failure of the infrastructure is not a
result of the program. It also adds `relation_info`, the plan
of the relation as applied (null for `none` and `replay`), which tells the caller whether the relation was
applicable and with which factor.

## 10. Differences between the backends

| | `local` | `lambda` |
|---|---|---|
| scratch | a new folder | `/tmp/b20`; all of `/tmp` emptied before and after |
| package hash | none; versions are in `run_log.environment` | SHA-256 of the sandbox zip |
| network | that of the machine | none |
| programs | committed scripts on `sandbox/local-allowlist.sha256` | any |

`local` takes `replay_result_sha256` where the analyst takes `replay_of`.

## 11. Limits of this design

- The log runs in the process of the program. It does not see a p-value computed by hand or from
  `stats.norm.sf`, private functions of the libraries, `pandas.read_csv` straight from `in/` or a
  filter through `df[...]`. The program can rewrite the log, kill the runner or forge the answer, so
  callers treat the answer as untrusted and the verification layer also reads the code.
- Access keys are removed from the output only when printed whole.
- `peak_memory_mb` covers the main process only.
- Behaviour on Lambda (`/proc`, subreaper, the form of an out-of-memory error) is verified by the
  deployment and the drills, not by the local tests.

## 12. Changes

Version 1: first version.
