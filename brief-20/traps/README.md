# Trap families: the common interface (part A)

Fourteen families, one folder each: `traps/<family>/`. Phase 4 wrote this file, the package `b20_traps`
(without `keys.py`, `bands.yaml`, `leak.py`, `leak_words.txt`: phase 5) and families 1 to 6. Phase 5
writes families 7 to 14 against this interface. `traps/` is not a Python package: load it through
`b20_traps.family.load_family(name)`.

Families: `simpson_reversal`, `confounding`, `collider`, `regression_to_mean`, `multiple_testing`,
`optional_stopping`, `survivorship`, `duplicate_leakage`, `unit_mixup`, `sentinel_outliers`,
`censoring`, `pseudo_replication`, `trap_free`, `null_effect`.

## 1. Files of a family

| File | Rule |
|---|---|
| `generator.py` | constants and four pure functions (section 2) |
| `reference.py`, `naive.py` | programs, at most 60 lines, one pair for all questions of the family and all its fresh sets |
| `contract.json` | analysis contract of `reference.py`, all 19 fields of S12 |
| `contract_naive.json` | analysis contract that honestly describes `naive.py`. Required when `MISTAKE_NAME` is set (owner decision 23: 12 trap families), absent otherwise. It must differ from `contract.json` |
| `contract.<variant>.json`, `contract_naive.<variant>.json` | optional, only with `QUOTAS`: overrides the file above for that variant |
| `mutation.json` | section 6 |

Nothing but these files (and `__pycache__`) lies in a family folder.

## 2. `generator.py`

No disk writes, no clock, no global randomness, no import of `reference.py` or `naive.py`.

Constants:

| Name | Type | Meaning |
|---|---|---|
| `FAMILY` | str | folder name |
| `VERSION` | str | `"1"` |
| `ROWS` | dict table -> int or (min, max) | rows per table, header not counted |
| `MISTAKE_NAME` | str or None | None only in `trap_free` and `null_effect` |
| `KEEP` | int | questions kept in the frozen set: 6, or 14 |
| `FRESH` | bool | True for the three families graded on fresh sets: `multiple_testing`, `optional_stopping`, `pseudo_replication` |
| `QUOTAS` | dict variant -> int, optional | the sum is `KEEP`; then `params["variant"]` is one of the keys and screening keeps a candidate only while its variant is not full |

Functions:

```python
draw_params(rng) -> dict                    # flat; JSON scalars or lists of scalars
draw_tables(rng, params, effect=None) -> dict[str, pandas.DataFrame]   # effect replaces the true effect, tests only
describe(params) -> (question: str, dictionary: dict, answer_spec: dict)  # never depends on the tables
process_truth(params) -> {"value": float | None, "expected_finding": bool | None}
```

`draw_tables` returns the tables in their final row order with their ID columns. Use
`b20_traps.csvout.shuffle_with_ids(rng, frame, id_column)` (shuffle, then IDs from 1); a time table is
sorted by time instead. Float columns are rounded by the writer to 6 decimals; scripts read the CSV.

`answer_spec` = `{"unit": str, "decimals": int, "needs_finding": bool}`.
**`needs_finding` and `expected_finding` are per question** (owner decision 22): `expected_finding` is a
bool exactly when `needs_finding` is true, else None. `needs_finding` is true in `multiple_testing`,
`optional_stopping`, `pseudo_replication`, `null_effect` (expected False) and in **five questions of
`trap_free` (expected True)**. For those five use `QUOTAS`, for example
`{"finding": 5, "share": 5, "weight": 4}`; `reference.py` emits `finding` only for that variant and
reads which variant it is from the tables, never from a column that names it.

## 3. Dictionary (same keys in all 14 families; unused ones empty)

```json
{"tables": [{"name": "cases", "key": "case_id", "lookup": false,
             "columns": [{"name": "case_id", "type": "int", "unit": "", "description": "...", "references": ""}]}],
 "population": "...",
 "sentinels": [{"column": "t.c", "values": [999], "meaning": "..."}],
 "flags": [{"column": "t.c", "meaning": "..."}],
 "cluster": null,
 "causal_graph": [{"from": "t.a", "to": "t.b"}],
 "conversions": [{"column": "t.c", "unit_column": "t.u", "units": {"kWh": 1, "MJ": 0.277778}}],
 "pairs": [["t.before", "t.after"]],
 "design": "",
 "decision_rule": {"alpha": null, "sides": null, "scope": ""}}
```

Column `type` is `int`, `float`, `str` or `bool`; `unit` of a dimensionless column is `""`. Every table
column is described, in table order. `key` is the row-ID column, `references` is `"table.column"` of the
parent key or `""`, `lookup` marks a code list; `conversions` (unit column, size of each unit in a common
base) and `pairs` (the two compared versions of a wide table) are read by `b20_exec/relations.py`. The
dictionary states facts about the data, never advice or a warning.

## 4. Programs (S2, S3)

One file. Allowed imports: `numpy`, `pandas`, `scipy`, `statsmodels`, `math`, `b20_rt`. Read with
`b20_rt.load_table(name)`, finish with one `b20_rt.emit(answer=..., finding=..., n_used=...)`, drop rows
with `df = b20_rt.drop(df, mask, reason)`. The naive script does exactly one thing wrong. No family name,
mistake name or word of the leak list anywhere in a program or contract, comments included.

Edit sites of `reference.py` (step 12): a line `# site: <type>` directly before one statement of this
form, each type at most once (the comment and the statement may
be indented inside a function); the script must still run when the statement is removed or replaced.

| Type | Statement after the comment |
|---|---|
| `drop_filter` | `df = b20_rt.drop(df, <mask>, <reason>)` |
| `wrong_denominator` | `DENOM = <expr>`, with `ROWS_ALL = len(...)` right after loading |
| `wrong_group_key` | `GROUP_KEY, GROUP_A, GROUP_B = "<column>", <a>, <b>` (both `None` for a continuous column) |
| `skip_unit_conversion` | `df["x"] = df["x"] * <constant>` |
| `ignore_censoring` | `EVENT = <expr>` |
| `repeat_until_significant` | `STAT, P = run_test(df)` |

## 5. Contracts

The 19 fields of S12: `tables`, `population` {`table`, `include` [{`column`, `op`, `value`}],
`dedupe_by`}, `unit_of_analysis`, `cluster`, `outcome`, `groups` {`column`, `compare`, `reference`} or
null, `adjust_for`, `missing`, `censoring`, `sentinels`, `measure` {`statistic`, `contrast`},
`operation`, `unit`, `test` or null, `n_tests`, `correction`, `looks`, `stopping_rule` {`kind`,
`planned_n`}, `seeds`. Columns are written `table.column`. All 19 keys are present; unused is null, `[]`
or `"none"`.

## 6. `mutation.json`

```json
{"types": ["drop_filter", "wrong_denominator", "wrong_group_key"],
 "equals_named_mistake": null,
 "surrogate_key": {"column": "cases.desk", "a": "d1", "b": "d2"}}
```

`types` are the edit types that apply (order of the table above); each has its site in `reference.py`.
`surrogate_key` is null when `wrong_group_key` is not listed; the surrogate has a real effect on the
result. `equals_named_mistake` is the omitted type that would reproduce `naive.py`, or null.

## 7. Keys, bands, seeds

- `reference_value` is the output of `reference.py` on the table, `mistake_value` that of `naive.py`;
  bands are value -/+ `t`; a candidate with `|naive - reference| < 3t` is dropped.
- `t` lives only in `b20_traps/bands.yaml` (phase 5), one line per family:
  `<family>: {kind: abs, t: 1.5}`; `kind` is `abs` or `rel` (share of `|reference|`); phase 5 may add kinds.
  Families 1 to 6, all `abs`: 1.5, 0.3, 0.04, 0.6, 0.3, 0.15.
- `b20_traps/keys.py` (phase 5) offers the function that `build.py` calls:
  `make_labels(module, reference_vars, naive_vars, tables, truth) -> (labels, drop_reason)`, where
  `module` is the loaded `generator.py`, `labels` has the S5 label fields except `task_id`, and
  `drop_reason` is None or a short code.
- Seed rule: `seed_for(20270101, "analysis", taskset_id, "<purpose>-<family>-params|rows", index)`,
  purposes `frozen`, `dev`, `fresh`, `dev_fresh`; index = candidate order from 0, fresh sets
  `candidate * 100 + k`. A family gets a ready `rng` and never sees the path.

## 8. Shared code

| Module | Content |
|---|---|
| `b20_traps.family` | `seed` (the stub `traps/seed.py`), `load_family(name)`, `check_layout(name)`, `candidate(module, purpose, index)`, `fresh_tables(module, purpose, index, k, params)` |
| `b20_traps.csvout` | `csv_bytes(frame)`, `shuffle_with_ids`, `ndjson_bytes`, `sha256_hex` |
| `b20_traps.inproc` | `run_program(source, tables)`: runs a **committed** script in this process with a stand-in `b20_rt` |
| `b20_traps.dictionary` | `column`, `table`, `make`: the dictionary of section 3 |
| `b20_traps.build` | `source()`: the object that `b20_grade` (screen, freeze, fresh) asks for candidates, keys and fresh tables; `b20_grade` writes the set files |
| `b20_traps.check_family` | `python -m b20_traps.check_family <family>` |

## 9. Done (one family)

`check_family <family>` runs 20 candidates of purpose `dev`, prints a table and exits 0 only if: two
generations give the same bytes and sizes hold (1 MB per question, fresh sets 2,000 rows); `|naive -
reference| >= 3t` on all 20 (finding families: the rates on the card, `--rates`); the reference is within
3 standard errors of the process truth on average; both scripts run in under 10 s, `result_vars` follow
S3 and both contracts are complete; removing the filter, swapping the key or changing the denominator or
unit leaves the band in at least 18 of 20; the leak list finds nothing and the dictionary has every key.
The second, differently written computation of the reference is a test in `tests/`.

## 10. Rules for whoever writes a family

Write only in your family folder. Numbers on the card are binding: when the check fails, do not change
thresholds or pick seeds, report the measured values. No commit, no install, nothing on AWS or GitHub,
no model calls, no further agents.
