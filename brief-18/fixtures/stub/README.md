# Stub of Brief 18

Synthetic data for the tests and the demo, written by `tools/make_stub.py`. No number from it is a result.

|File|Content|
|---|---|
|`tasks.ndjson`, `labels.ndjson`|60 triage tasks (`calibration` 48, `test` 12) and their labels|
|`llm_tasks.ndjson`, `llm_labels.ndjson`|20 tasks for the LLM leg (10 and 10) and their labels|
|`predictions.ndjson`|`predictions-v1`: the arms `majority`, `rules` and `model` on the 60 tasks|
|`golden-ids.txt`|12 `calibration` tasks that set the cut-offs|
|`model-stub.json`|weights of the stand-in model; `artefact_sha256` is the hash of this file|
|`SHA256SUMS`|hashes of all files above except the predictions, which carry the hash of this list as `taskset_sha256`|

There is no `holdout` split: labels of a holdout are never in Git, not even invented ones. The stub is too small to
certify anything, so "nothing certified" is the expected result.
