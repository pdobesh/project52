# Real results of earlier briefs

Lines of `eval-result-v1` with `source = real`. Each `<suite>.ndjson` has a `<suite>.provenance.json` with
repository, commit, path and SHA-256 of the source. A further set (Brief 10) is two more files of the same
shape; the report, the re-analysis and the site read them without a code change.

## `b16-real-b05` (Brief 5)

15 synthetic triage cases, Nova Lite, run on 2026-12-15: arm `rules` with 1 trial per case, `single-shot`
and `tool` with 3 trials each, 105 lines.

**The source file is not copied.** It holds model answers, and result files here hold no response text.
`extract_b05.py` reads it at the pinned commit, checks its hash and writes the lines:

    PYTHONPATH=brief-16 python brief-16/fixtures/real/extract_b05.py --repo <clone of project45>

|Field|Origin|
|---|---|
|`task_id`|first 16 hex of the SHA-256 of `pdobesh/project45/case/<case>`; the case names of Brief 5 name the fault|
|`arm`|`mode`; `baseline` is called `rules`|
|`trial_no`, `input_tokens`, `output_tokens`, `latency_ms`|copied|
|`is_correct`|final root cause equals the expected one; the action class is not graded here|
|`violation`|true when the checks of Brief 5 stopped the answer: `model_error`, `evidence_ref` or `policy`|
|`outcome`|`correct`; else `no_answer` for `model_error`, `escalated` for another violation, `wrong` for the rest|
|`cost_usd`|computed: tokens times the price list that Brief 5 committed; the sums equal the totals in the source|
|`run_id`|made from the time of the report and the hash of the source|
|`occurred_at`|time of the whole report; **the source has no time per trial**|
|`config_hash`, `plan_sha256`, `taskset_sha256`|null: Brief 5 had none|

Token counts are those of the source. It reports 0 tokens for calls whose answer Bedrock rejected in
`single-shot`, and fewer than were used in `tool`, so tokens and cost are lower bounds.

A task counts as passed when more than half of its trials are correct, the rule of Brief 5.
