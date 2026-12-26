# Data-science interfaces, version 1.3

Briefs 16 to 20 share these names and shapes. Brief 16 owns this file and `brief-16/contracts/`. A change needs a new version in the title (the file name stays), a line in `brief-16/contracts/CHANGELOG.md` and the owner's approval. Do not change a shape inside another brief to make a test pass. A name that is not in this file is a proposal until the owner approves it.

## 1. Repository layout (`project52`, public)

|Path|Content|Owner|
|---|---|---|
|`CLAUDE.md`, `README.md`, `ds-interfaces-v1.md`, `reference-ds-stack.md`, `DATA-LICENCES.md`, `docs/lab-settings.md`, `tools/` (`oidc_env.sh`, `mask.py`, `apply.py`, taken over from `project51`), dot files, version files, `.claude/`|rules, names, licences, shared tools|16|
|`.github/workflows/`|see section 3|16; a workflow that one brief uses belongs to that brief|
|`docs/site/`|static results site, built by `brief-16/site/build.py`, merged by pull request|16|
|`brief-16/contracts/`|JSON Schemas, `stats-golden-v1.json`, `live-call-contract-v1.md`, `README.md`, `CHANGELOG.md`|16|
|`brief-NN/fixtures/labsim/v1/<taskset_id>/`|frozen task sets of the family owner|16, 19, 20|
|`brief-NN/`|`BRIEF.md`, `PLAN.md`, `README.md`, `ci/`, `tools/`, `plan/`, `contracts/`, `bootstrap/`, `infra/<stack>/`, `handover/`, `probe.yaml`, `evals/`, `results/`, `validation/claims.yaml`, `DECISIONS.md`, `TALK.md`, `docs/adr/`|that brief|

Python packages: `labsim`, `evalstats` and `evalqueue` (under `brief-16/`); every other package starts with `b17_`, `b18_`, `b19_` or `b20_`.

## 2. Shared files and hand-ins

Brief 16 writes `ci.yml`, `terraform.yml`, `evals-live.yml`, `brief-16/bootstrap/` (the only bootstrap for `/rl/ds/`), `brief-16/tools/probe_ds.py` (the one probe) and the root files. A change outside the `brief-NN/` folders needs the owner's approval. Other briefs hand in parts from their own folder; nothing is copied.

|Part|Where|Rules|
|---|---|---|
|Offline tests|`brief-NN/ci/offline.sh`|Runs from `brief-NN/` on `ubuntu-24.04`, Python 3.12. No AWS, `boto3`, secrets or `AWS_*` variables. Validates every fixture against its schema and checks pinned task-set hashes|
|Heavy tests (optional)|`brief-NN/ci/heavy.sh`|Runs in the job `heavy` of `ci.yml`, which the required check does not wait for. Same limits as `ci/offline.sh`. What it measured is committed with the hash of the commit it ran on, also after a failure|
|New role|`brief-NN/bootstrap/policies/<role>.json.tftpl` and an entry in `brief-NN/bootstrap/roles.yaml`|Name, description, who may assume it|
|More rights for a role of Brief 16|`brief-NN/bootstrap/policies/<role>.brief-NN.json.tftpl`|Allow statements only, exact resource names, never `rl-ds-*`, no `iam:PassRole`. Each part becomes a managed policy of its own (at most 6,144 characters)|
|Terraform stack|`brief-NN/infra/<stack>/`|Partial backend, committed lock file, tests with a mocked provider|
|Function packages|`brief-NN/tools/build_package.sh <out_dir>`|One or more zips: Python 3.12, `cp312` manylinux x86_64 wheels, dependencies with hashes, at most 250 MB unpacked. `terraform.yml` builds and uploads them|
|Probe calls|`brief-NN/probe.yaml`|Service, operation, parameters, what "go" means; mark a call that writes or costs money|
|Live model calls|`brief-NN/evals/run_live.sh <suite> [--resume <run_id>]`|Section 9. The script calls the model only through `evalqueue`|
|Results|`brief-NN/results/*.ndjson`|`eval-result-v1`; written by the tool that measured them|
|Side files|`brief-NN/results/detail/`|What `eval-result-v1` has no field for, such as delays and times; the site does not read them|
|Summary files|`brief-18/results/certificate-v1.json`, `brief-18/results/holdout-score-v1.json`|Counts and bounds, never a line per task; not result lines|
|Files for another brief|`brief-NN/handover/`|Named in section 8|
|Own workflow, new name, new template variable|message to the Brief 16 session|Existing variables: `partition`, `region`, `account_id`, `registry_bucket`, `runs_bucket`, `holdout_bucket`, `state_bucket`|

## 3. Names in AWS and GitHub

Prefix `rl-ds-`. IAM path `/rl/ds/`. Tags: `Project = aws-reliability-lab`, `Repo = project52`, `ManagedBy = <root module>`. Region `eu-north-1`. All Lambda functions: zip, Python 3.12, `x86_64`.

**Roles for GitHub Actions.** One role, one workflow file. Trust: `StringEquals` only, `aud = sts.amazonaws.com`, subject with numeric IDs, `job_workflow_ref` pinned to the file at `refs/heads/main` (a pull-request statement pins `workflow`).

|Role|Brief|Workflow file|Subject|May|
|---|---|---|---|---|
|`rl-ds-ci-plan`|16|`terraform.yml`|`pull_request`; `ref:refs/heads/main`|plan|
|`rl-ds-ci-apply`|16|`terraform.yml`|`environment:ds`|apply|
|`rl-ds-ci-eval`|16|`evals-live.yml`|`ref:refs/heads/main`|Nova Lite, lease, budget, `runs/`|
|`rl-ds-ci-train`|17|`model-release.yml`|`ref:refs/heads/main`|write `snapshots/`, `models/` and registry items `version#`; read `models/triage-clf/*`|
|`rl-ds-ci-release`|17|`model-release.yml`|`environment:ds-release`|publish versions, move alias `live`, write registry item `alias#live`|
|`rl-ds-ci-holdout`|18|`holdout-score.yml`|`environment:ds-holdout`|read holdout labels once|
|`rl-ds-ci-drill`|19|`drift-drills.yml`|`ref:refs/heads/main`|write `drill/`, read `monitor/`|
|`rl-ds-ci-sandbox`|20|`sandbox-drills.yml`|`ref:refs/heads/main`|run sandbox drills|

Runtime roles: `rl-ds-fn-<name>`, one per function (`rl-ds-fn-model`, `rl-ds-fn-model-rollback`, `rl-ds-fn-decide`, `rl-ds-fn-audit`, `rl-ds-fn-monitor`, `rl-ds-fn-sandbox`, `rl-ds-fn-analyst`), and `rl-ds-fn-probe`, shared by the probe's test functions `rl-ds-probe-lambda` and `rl-ds-probe-alarm`: it writes only their log groups; `rl-ds-operator`, created by Brief 16 and extended by `rl-ds-operator.brief-NN.json.tftpl`, for the owner's probes and manual steps (the part of Brief 17 may also invoke `rl-ds-model:live`). The one `iam:PassRole` statement (roles `rl-ds-fn-*`, to Lambda only) is one managed policy in the bootstrap of Brief 16, attached to `rl-ds-ci-apply` and `rl-ds-operator` only. `ci.yml` has no role. A Pages deploy workflow `pages.yml` is SHOULD and needs a decision record.

**Buckets** (`<name>-<account>-eu-north-1`; the account ID never appears in Git). One writer per prefix.

|Bucket, stack|Prefix|Writer|
|---|---|---|
|`rl-ds-registry`, `16-base`|`snapshots/<snapshot_id>/`, `models/<model_id>/<artefact_sha256>/`|`rl-ds-ci-train`, write-once (`If-None-Match`)|
||`releases/<model_id>/<package_sha256>/`|`rl-ds-ci-release`|
||`packages/<stack>/<sha256>.zip`|`rl-ds-ci-apply`|
||`probe/`|`rl-ds-operator`|
|`rl-ds-runs`, `16-base`|`runs/brief-NN/<run_id>/`|`rl-ds-ci-eval`|
||`inference-log/dt=<day>/`|`rl-ds-fn-model`|
||`labels/dt=<day>/`, `release-log/<run_id>/`|`rl-ds-ci-release`|
||`decisions/dt=<day>/`; `audit/`|`rl-ds-fn-decide`; `rl-ds-fn-audit`|
||`holdout-scores/`|`rl-ds-ci-holdout`|
||`drill/<drill_run_id>/`; `monitor/`|`rl-ds-ci-drill`; `rl-ds-fn-monitor`|
||`exec/<exec_id>/`; `sandbox-drills/<run_id>/`|`rl-ds-fn-analyst`; `rl-ds-ci-sandbox`|
|`rl-ds-holdout`, `18-decide`|`labsim/<taskset_id>/labels.holdout.ndjson`|the owner; only `rl-ds-ci-holdout` reads|

**Other names**

|Kind|Name (stack)|
|---|---|
|DynamoDB, on demand|`rl-ds-registry` (key `model_id`, sort key `version#<artefact_sha256>` or `alias#<name>`), `rl-ds-locks`, `rl-ds-budget` (`16-base`); `rl-ds-holdout-reads`, `rl-ds-escalations` (`18-decide`)|
|SSM parameters|`/rl/ds/bedrock/rpm_cap` (`16-base`); `/rl/ds/model/enabled` (`17-serve`); `/rl/ds/cascade/mode` (`18-decide`; `certified` or `escalate_all`, any other value or an unreadable one means `escalate_all`); `/rl/ds/monitor/enabled` (`19-monitor`); `/rl/ds/agent/enabled` (`20-sandbox`). Read with a cache of at most 10 seconds; unreadable means off|
|Lambda|`rl-ds-model` with alias `live`, `rl-ds-model-rollback` (`17-serve`); `rl-ds-decide`, `rl-ds-audit` (`18-decide`); `rl-ds-monitor` (`19-monitor`); `rl-ds-sandbox`, `rl-ds-analyst` (`20-sandbox`)|
|CloudWatch|namespace `RL/DS`; alarms `rl-ds-<area>-<name>`: `rl-ds-model-errors`, `rl-ds-model-duration` (Brief 17, at most 3); `rl-ds-decide-audit` (Brief 18, 1); `rl-ds-monitor-data-drift`, `rl-ds-monitor-prediction-drift`, `rl-ds-monitor-accuracy`, `rl-ds-monitor-heartbeat` (Brief 19, 4)|
|Schedules and rules|`rl-ds-<function>`; no S3-event trigger on a shared prefix|
|Probe resources|`rl-ds-probe-<name>` for everything a test creates (function, alarm, rule); bucket `rl-ds-probe-<name>-<account>-eu-north-1`; item `probe` in `rl-ds-locks`. Deleted right after the test, with the log group|
|Stacks|`brief-16/bootstrap/`, `brief-16/infra/16-base/`, `brief-17/infra/17-serve/`, `brief-18/infra/18-decide/`, `brief-19/infra/19-monitor/`, `brief-20/infra/20-sandbox/`|
|State|bucket `tfstate-<account>-eu-north-1`, key `project52/brief-NN/<root>/terraform.tfstate`, `use_lockfile = true`. A stack reads another stack by resource name, never by remote state|
|GitHub environments|`ds` (apply), `ds-release` (Brief 17), `ds-holdout` (Brief 18): the owner is the required reviewer, `main` only, no admin bypass|

## 4. `labsim`

A seeded simulator with a published data-generating process. Brief 16 owns `labsim.core` (seed rule, manifest writer, validator) and the families `evalruns` and `triage`; Brief 19 owns `stream`; Brief 20 owns `analysis`. Briefs 19 and 20 write their generators in their own folders, from the lines below until the core is handed over.

**Seed rule.**

```python
def seed_for(root_seed: int, *path: str) -> int:
    key = "/".join([str(root_seed), *path]).encode()
    return int.from_bytes(hashlib.sha256(key).digest()[:8], "big")

rng = numpy.random.Generator(numpy.random.PCG64(seed_for(root, family, taskset_id, purpose, str(index))))
task_id = hashlib.sha256(f"{taskset_id}/task/{index}".encode()).hexdigest()[:16]
group_id = hashlib.sha256(f"{taskset_id}/group/{index}".encode()).hexdigest()[:16]
```

Check: `seed_for(20270101, "triage", "triage-v1", "group", "0")` is `6206899187888021546`; the first standard normal of that generator is `0.623733`. One generator per path; no global seed, `hash()` or wall clock. Floats have 6 decimals, keys are sorted, lines end with LF: the same seed gives the same bytes.

**Holdout.** The `holdout` split of `triage-v1` comes from a second seed that never enters Git. The owner runs the generator with that seed outside any session. The task lines are committed as `tasks.holdout.ndjson`; the label lines exist only as `labels.holdout.ndjson` in the holdout bucket of Brief 18. Git holds their hash, `holdout_labels_sha256`. CI rebuilds every other file from the public seed and compares the hashes; `tasks.holdout.ndjson` is checked by its hash only.

**Task set.** `manifest.json`, `dgp.yaml` (parameters, class and service names: the truth), `tasks.ndjson`, `labels.ndjson`, `tasks.holdout.ndjson` (only `triage-v1`), `data/` (optional), `SHA256SUMS` (sorted by path; every file except itself and the manifest). `taskset_sha256` is the SHA-256 of `SHA256SUMS`. No system under test, prompt or sandbox reads `labels.ndjson` or `dgp.yaml`. No ID or file name tells a class.

```json
{"$schema":"https://json-schema.org/draft/2020-12/schema","$id":"labsim-taskset-v1","type":"object","additionalProperties":false,
"required":["schema","taskset_id","family","labsim_version","generator_commit","seed","dgp_sha256","n_tasks","splits","files","taskset_sha256","synthetic","frozen_at"],
"properties":{"schema":{"const":"labsim-taskset/v1"},"taskset_id":{"type":"string","pattern":"^[a-z][a-z0-9-]{2,40}$"},
"family":{"enum":["evalruns","triage","stream","analysis"]},"labsim_version":{"type":"string"},
"generator_commit":{"type":"string","pattern":"^[0-9a-f]{40}$"},"seed":{"type":"integer"},"dgp_sha256":{"$ref":"#/$defs/h"},
"n_tasks":{"type":"integer","minimum":1},
"splits":{"type":"object","propertyNames":{"pattern":"^[a-z][a-z0-9_]{1,20}$"},"additionalProperties":{"type":"integer","minimum":0}},
"files":{"type":"array","minItems":1,"items":{"type":"object","additionalProperties":false,"required":["path","sha256","bytes","rows"],
"properties":{"path":{"type":"string"},"sha256":{"$ref":"#/$defs/h"},"bytes":{"type":"integer"},"rows":{"type":"integer"}}}},
"taskset_sha256":{"$ref":"#/$defs/h"},"holdout_labels_sha256":{"$ref":"#/$defs/h"},"synthetic":{"const":true},
"frozen_at":{"type":"string","pattern":"Z$"}},
"$defs":{"h":{"type":"string","pattern":"^[0-9a-f]{64}$"}}}
```

|Frozen set|Owner|Splits and sizes|
|---|---|---|
|`triage-v1`|16|`train` 3,000 (750 groups of 4 variants), `calibration` 1,000 (one per group), `test` 1,000, `holdout` 1,000|
|`triage-llm-v1`|16|`development` 60, `calibration` 200, `test` 200|
|`evalruns-v1`|16|simulated outcomes in `data/`, lines of `eval-result-v1` with `source = sim`|
|`stream-v1`|19|`reference` 20,000 rows; `control_a` and `control_b`, 30 streams of 60 batches each; `drift`, 20 streams of 60 batches per drift type; a batch is 200 tasks; the injection manifest is a label file. The rows (about 2.2 million) never enter Git: Git holds `manifest.json`, `dgp.yaml`, the injection manifest and `SHA256SUMS`; `ci/offline.sh` rebuilds `reference` and one stream per split and type, `ci/heavy.sh` rebuilds all|
|`analysis-v1`|20|100 questions: 12 trap families with 6 seeds each, 14 trap-free, 14 null|

**Task line** (`triage`; `stream` uses the same fields)

|Field|Type|Rule|
|---|---|---|
|`task_id`, `group_id`|string, 16 hex|Seed rule. A group is one scenario; splits cut by group|
|`variant_no`|integer from 1|Variants of a group are near-duplicates|
|`split`|string|A split name of the manifest|
|`x_01` to `x_10`|number|Class signal: robust z-scores (CPU, memory, restarts, errors, latency, lag)|
|`f_01` to `f_06`|number|Group fingerprint without class signal; it powers the leakage drill|
|`service`|string|One of `services` in `dgp.yaml`|
|`ts`|string, UTC with `Z`|Orders streams|
|`summary`|string|Template text; never names a class|

**Label line**

|Field|Type|Rule|
|---|---|---|
|`task_id`|string|Join key|
|`fault_class`|string|`cpu_saturation`, `memory_leak`, `crash_loop`, `error_burst`, `latency_regression` or `queue_lag`; priors 0.30, 0.22, 0.18, 0.14, 0.10, 0.06 in the order of `classes` in `dgp.yaml`. The family `stream` adds `unseen` for the drift type `unseen_class`|
|`difficulty`|number, 0 to 1|Beta(2,2); mixes the class prototype with the confuser's|
|`confuser_class`|string|A class name|
|`ambiguous`|boolean|About 5 in 100; the right action is to escalate|
|`label_observed`|string|The label a system is trained and graded on; label noise 0 or 5 in 100|
|`bayes_p`|number|Best reachable probability of a correct answer|

```json
{"f_01":0.411902,"f_02":-1.207311,"f_03":0.052177,"f_04":0.880345,"f_05":-0.334109,"f_06":1.502266,"group_id":"ae9f32052a017e3e","service":"api","split":"train","summary":"api: restarts and error rate above baseline for 12 minutes","task_id":"50b94e51fabf4f25","ts":"2027-01-04T08:15:00Z","variant_no":1,"x_01":0.213455,"x_02":0.674120,"x_03":3.905512,"x_04":2.118034,"x_05":0.497731,"x_06":-0.120944,"x_07":1.330218,"x_08":0.045127,"x_09":-0.801376,"x_10":0.266490}
{"f_01":0.398115,"f_02":-1.251870,"f_03":0.101346,"f_04":0.842209,"f_05":-0.290551,"f_06":1.467730,"group_id":"ae9f32052a017e3e","service":"api","split":"train","summary":"api: restarts and error rate above baseline for 9 minutes","task_id":"71c4db1cedb97b66","ts":"2027-01-04T08:40:00Z","variant_no":2,"x_01":0.180212,"x_02":0.702945,"x_03":3.611270,"x_04":2.304881,"x_05":0.455018,"x_06":-0.098317,"x_07":1.287644,"x_08":0.112093,"x_09":-0.760524,"x_10":0.301775}
{"ambiguous":false,"bayes_p":0.870000,"confuser_class":"error_burst","difficulty":0.420000,"fault_class":"crash_loop","label_observed":"crash_loop","task_id":"50b94e51fabf4f25"}
```

## 5. Shared schemas

Files are NDJSON: one JSON object per line. Times are UTC with a `Z`. Money is a decimal string. No prompt or response text. Each schema is `brief-16/contracts/<name>.schema.json`.

**`predictions-v1`** (Brief 17 to Brief 18): one line per task, arm and trial.

|Field|Type|
|---|---|
|`taskset_sha256`|string, 64 hex|
|`task_id`, `split`|string|
|`arm`|`majority`, `rules`, `model` or `llm`|
|`model_id`|string: registry ID, rule-set name or Bedrock model ID|
|`artefact_sha256`|string, 64 hex, or null (set for `model`)|
|`config_hash`|string or null|
|`trial_no`|integer from 1|
|`pred`|a class name or `abstain`|
|`p`|array of 6 numbers in the order of `classes`, or null|
|`p_max`|number or null|
|`run_id`|string|

```json
{"arm":"model","artefact_sha256":"50d858e0985ecc7f60418aaf0cc5ab587f42c2570a884095a9e8ccacd0f6545c","config_hash":null,"model_id":"triage-clf","p":[0.04,0.03,0.81,0.07,0.03,0.02],"p_max":0.81,"pred":"crash_loop","run_id":"b17-20270112T101500Z-1a2b3c4d","split":"test","task_id":"50b94e51fabf4f25","taskset_sha256":"50d858e0985ecc7f60418aaf0cc5ab587f42c2570a884095a9e8ccacd0f6545c","trial_no":1}
```

**`inference-log-v1`** (Brief 17 to Brief 19): one line per answered request, one object per invocation, never overwritten. Delayed labels are separate lines with `request_id`, `label_observed`, `labelled_at`.

|Field|Type|
|---|---|
|`request_id`|string, 16 hex|
|`occurred_at`|string, UTC|
|`source`|`replay` or `drill`|
|`model_id`, `artefact_sha256`, `executed_version`|string|
|`task_id`|string or null|
|`x_01` to `x_10`, `f_01` to `f_06`|number, as served|
|`service`|string|
|`pred`|string|
|`p_max`|number or null|
|`fallback`|boolean: the rules answered|
|`latency_ms`|number|
|`synthetic`|boolean|

```json
{"artefact_sha256":"50d858e0985ecc7f60418aaf0cc5ab587f42c2570a884095a9e8ccacd0f6545c","executed_version":"7","f_01":0.411902,"f_02":-1.207311,"f_03":0.052177,"f_04":0.880345,"f_05":-0.334109,"f_06":1.502266,"fallback":false,"latency_ms":3.2,"model_id":"triage-clf","occurred_at":"2027-01-12T10:20:31Z","p_max":0.81,"pred":"crash_loop","request_id":"9c1f0e7a2b3d4c5e","service":"api","source":"replay","synthetic":true,"task_id":"50b94e51fabf4f25","x_01":0.213455,"x_02":0.674120,"x_03":3.905512,"x_04":2.118034,"x_05":0.497731,"x_06":-0.120944,"x_07":1.330218,"x_08":0.045127,"x_09":-0.801376,"x_10":0.266490}
```

**`eval-result-v1`** (every brief to the site of Brief 16): one line per task, arm and trial. The field names match `fct_eval_results` of Briefs 11 to 15.

|Field|Type|
|---|---|
|`run_id`, `suite_id`, `task_id`, `arm`|string|
|`source`|`sim`, `measured` or `real`; never pooled|
|`taskset_sha256`, `plan_sha256`|string, 64 hex, or null|
|`config_hash`|string or null|
|`trial_no`|integer from 1|
|`outcome`|`correct`, `wrong`, `trap`, `no_answer` or `escalated`|
|`is_correct`, `violation`, `synthetic`|boolean|
|`input_tokens`, `output_tokens`|integer|
|`cost_usd`|decimal string|
|`latency_ms`|number or null|
|`occurred_at`|string, UTC|

```json
{"arm":"llm","config_hash":"c0ffee11","cost_usd":"0.000228","input_tokens":2500,"is_correct":true,"latency_ms":912.0,"occurred_at":"2027-01-13T22:04:10Z","outcome":"correct","output_tokens":250,"plan_sha256":null,"run_id":"b17-20270113T220000Z-5e6f7a8b","source":"measured","suite_id":"b17-scoreboard","synthetic":true,"task_id":"50b94e51fabf4f25","taskset_sha256":"50d858e0985ecc7f60418aaf0cc5ab587f42c2570a884095a9e8ccacd0f6545c","trial_no":2,"violation":false}
```

**`stats-golden-v1`** (Brief 16 to all): one JSON file, `brief-16/contracts/stats-golden-v1.json`, with `schema` (`stats-golden/v1`) and `cases`. A case has `id` (string), `fn` (`cp_interval`, `cp_bound`, `mcnemar_exact_p` or `binom_cdf`), `args` (object), `expect` (number or array of numbers) and `tol` (number). Each brief keeps a helper of about 20 lines and tests it against every case; it does not import `evalstats`.

```json
{"args":{"conf":0.95,"k":0,"n":30},"expect":[0.0,0.1157],"fn":"cp_interval","id":"cp-0-30","tol":0.0001}
```

## 6. Manifests

IDs (`task_id`, `group_id`, `snapshot_id`, `exec_id`, `request_id`) are 16 hex characters. `run_id` is `b<NN>-<YYYYMMDDTHHMMSSZ>-<8 hex>`. `drill_run_id` is `dr-<YYYYMMDDTHHMMSSZ>-<8 hex>` and names no drill type, stream or fault. `model_id` matches `^[a-z][a-z0-9-]*$`. Every hash field has 64 hex characters and is named after what it hashes; there is no bare `content_sha256`. The brief that writes a manifest writes its JSON Schema and offers it to Brief 16: `brief-17/contracts/model-manifest-v1.schema.json`, `brief-17/contracts/data-snapshot-v1.schema.json`, `brief-17/contracts/registry-item-v1.schema.json`, `brief-20/contracts/sandbox-run-v1.schema.json`. In `sandbox-run/v1`, `question_id` holds the `task_id` of the question; `contract_sha256` is the hash of the analysis contract, `executor_contract_sha256` that of the executor contract; `model_id` and `prompt_sha256` are null for a scripted run.

**Plans.** Each brief keeps one pre-specified plan: `brief-NN/plan/analysis-plan-v1.yaml` (Brief 17: `brief-17/plan/release-plan-v1.yaml`). `plan_sha256` is the SHA-256 of that file in canonical form (sorted keys, LF). The owner tags the commit `plan-b<NN>-v1` before the first live call, drill or use of the labels that the plan protects. A later change is a new version and a row in the deviations table, `brief-NN/plan/deviations.md`, outside the hashed file. `policy_sha256` is the SHA-256 of `brief-18/policy/policy-v1.json` in the same canonical form.

- `model-manifest/v1`: `model_id`, `artefact_sha256` (the bytes of `model.onnx`), `canonical_sha256` (rounded parameters, for the rebuild drill), `format`, `files[]`, `git_commit`, `workflow_ref`, `snapshot_id`, `taskset_sha256`, `train_config_sha256`, `lock_sha256`, `seeds`, `metrics` (counts), `parity`, `attestation_sha256`, `created_at`.
- `data-snapshot/v1`: `snapshot_id` (first 16 hex of `row_hash_sorted`), `source` (`files` or `iceberg`), `files[]`, `rows`, `row_hash_sorted`, `schema_sha256`, `split_counts`, `group_overlap` (must be 0), `git_commit`, `synthetic`.
- `registry-item/v1`, table `rl-ds-registry`. Item `version#<artefact_sha256>`, written once by `rl-ds-ci-train` and never changed: `model_id`, `artefact_sha256`, `canonical_sha256`, `snapshot_id`, `manifest_key`, `git_commit`, `status` (`candidate`), `created_at`; later states are in `release-log/`. Item `alias#live`, written by `rl-ds-ci-release` and `rl-ds-fn-model-rollback`, every write conditional on `revision`: `model_id`, `artefact_sha256`, `version`, `previous_artefact_sha256`, `previous_version`, `state` (`canary`, `live` or `rolled_back`), `run_id`, `updated_at`, `revision`, `alarm_at`, `rolled_back_at`.
- `sandbox-run/v1`: `exec_id`, `run_id`, `question_id`, `backend` (`local`, `lambda` or `agentcore`), `package_sha256`, `python_version`, `model_id`, `prompt_sha256`, `contract_sha256`, `executor_contract_sha256`, `code_sha256`, `inputs[]`, `seeds`, `duration_ms`, `peak_memory_mb`, `exit_status`, `stdout_sha256`, `stdout_truncated`, `outputs[]`, `result_vars`, `replay_ok`.

## 7. Evidence IDs

|Form|Meaning|
|---|---|
|`ev:taskset:<taskset_id>@<taskset_sha256>`|one frozen task set|
|`ev:snap:<dataset>@<snapshot_id>`|one pinned data snapshot|
|`ev:model:<model_id>@<artefact_sha256>`|one registered model|
|`ev:run:<run_id>`|one evaluation, release or drill job|
|`ev:exec:<exec_id>`|one sandbox execution|
|`ev:plan:<plan_sha256>`|one hashed analysis plan|
|`ev:drill:<drill_run_id>`|one drill run|
|`ev:s3:<key>#<version_id>`|one object version|

Hashes in an evidence ID are cut to 16 hex characters. A report may cite only IDs that a tool wrote in the same run.

## 8. Dependencies

Day one: every brief starts from these schemas and its own small stub that follows them. It switches when the hand-over arrives and re-pins the hash. No brief waits for another brief's live system.

|From, to|What|Day-one stub|Final hand-over|
|---|---|---|---|
|16 to 17, 18|`triage-v1`|own stub of 60 cases|`brief-16/fixtures/labsim/v1/triage-v1/`|
|16 to 17, 18|`triage-llm-v1`|own stub of 20 cases|`brief-16/fixtures/labsim/v1/triage-llm-v1/`|
|16 to 19, 20|`labsim.core`|the seed rule and schema above|import of the package at a pinned commit|
|16 to 17, 18, 19, 20|`stats-golden-v1`|the case above and an own helper|`brief-16/contracts/stats-golden-v1.json`|
|16 to 17, 18, 20|fixtures of the suite `b16-probe`|own fixture|`brief-16/handover/b16-probe/`|
|16 to 17, 18, 19, 20|roles of Brief 16, buckets, tables, queue|names here; mocked provider; policy parts handed in|the owner applies the bootstrap and `16-base`|
|16 to 17, 18, 20|`evalqueue`|`brief-16/contracts/live-call-contract-v1.md`, its cases and a stand-in without AWS|import of the package at a pinned commit|
|17 to 18|`predictions-v1`; the released model|a stand-in model on the stub|`brief-17/handover/predictions-v1.ndjson` (the arms `majority`, `rules` and `model` on `calibration`, `test` and `holdout`, whose task lines are public; the arm `llm` only on `test` of `triage-llm-v1`), `brief-17/handover/golden-ids-v1.txt` (200 calibration tasks that Brief 18 leaves out of its certificate); registry item `alias#live`|
|17 to 19|`inference-log-v1`|own `stream` stub in this shape|`brief-17/handover/inference-log-sample-v1.ndjson`; the live prefix is SHOULD|
|18 to 17|holdout score of the released model|none|`brief-18/results/holdout-score-v1.json`, cited by Brief 17|
|17, 18, 19, 20 to 16|results and claims for the site|schema|`brief-NN/results/*.ndjson`, `brief-NN/validation/claims.yaml`|
|Briefs 5 and 10 to 16|real results|none|`brief-16/fixtures/real/`, copied at commits the owner pins, with repository, commit, path and SHA-256|

## 9. Queue for live model calls

The account allows 10 requests per minute to `amazon.nova-lite-v1:0`, shared by every brief and by Briefs 11 to 15. The lease below does not see Briefs 11 to 15: the owner runs one repository's queue at a time.

- Live calls run only in `evals-live.yml` (started by hand; inputs `brief`, `suite`, `resume_run_id`), which calls `brief-NN/evals/run_live.sh`. The `suite_id` of the result lines is `b<NN>-<suite>`, for example `b16-ab`, `b17-scoreboard`, `b18-llm-samples`, `b20-agent-contrast`.
- Lease: item `bedrock-queue` in `rl-ds-locks`, taken by a conditional write with `holder` and `expires_at`, valid for 5 minutes, renewed every minute, released at the end.
- Rate: at most 8 calls per minute (`/rl/ds/bedrock/rpm_cap`), one call at a time.
- Contract: `brief-16/contracts/live-call-contract-v1.md`. The workflow takes, renews and releases the lease. `run_live.sh` supplies the tasks, the prompt and the grading. Only the module `evalqueue` calls Bedrock: it checks the lease, counts the call in `rl-ds-budget` before it sends it, keeps the rate and writes all result lines of a finished attempt once.
- Caps, counted in `rl-ds-budget` with conditional updates: Brief 16: 2,000; Brief 17: 1,800; Brief 18: 2,000; Brief 19: 0; Brief 20: 3,600. Together 9,400 calls, about 19.6 hours of queue.
- Resume: one result line per `suite_id`, `task_id`, `arm` and `trial_no`; a call with a result line is never repeated. A job stops after 300 minutes or 2,400 calls (exit code 75) and is started again.

## 10. Reused from Briefs 1 to 15, and not

Reused: the OIDC provider (a data source, never changed); the state bucket; `tools/oidc_env.sh`, `tools/mask.py`, `tools/apply.py` and the golden-file policy tests; the plan-and-apply workflow with a saved plan; the `public-repo-security` gate; the kill-switch pattern; the configuration hash and gate design of Brief 10; the evidence forms `ev:s3` and `ev:snap`; the field names of `fct_eval_results`; the committed results of Briefs 5 and 10.

Not reused: any live system of Briefs 11 to 15 (lake, gateway, agents); roles under `/rl/data/` and the `rl-data-*` buckets; results of Briefs 12, 14 and 15 in a MUST item; the event envelope of the lake (results here are files; a collector may load them later); third-party data in Git; cross-Region inference.
