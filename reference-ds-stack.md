# Reference for Briefs 16 to 20: model and agent stack on this account

State: 24 December 2026. Nothing here was run on the owner's account. Marks: **read** = a researcher opened the page (report in brackets); **M1** = read or measured by the merge agent on 24 Dec 2026, in a sandbox; **snippet** = a search result only; **check** = untried on this account: check with the probe before you build on it. Read the provider schema and the current AWS documentation before you write a resource. Names are those of `ds-interfaces-v1.md`.

## A1. Decisions

1. **Train in GitHub Actions, serve from a Lambda zip.** Runner `ubuntu-24.04`, Python 3.12, `x86_64`: CI tests the wheels that are deployed. The default SageMaker training quota is 0, and the serving package fits a zip.
2. **The registry of record is files:** write-once S3 objects, one DynamoDB item per alias, a Git tag. SageMaker Model Registry and an MLflow App are mirrors behind a probe; the account closes on 9 May 2027.
3. **"Signed" has one meaning.** The training job attests the model and its manifest with GitHub artifact attestations; the release job verifies; the loader compares the digest again. AWS Signer with Lambda code signing (`Enforce`) is a SHOULD and covers zips and layers only.
4. **The canary is a weighted alias on replayed requests.** The release job moves the alias; an alarm, an EventBridge rule and a function roll it back. CodeDeploy is a SHOULD. SageMaker serverless endpoints have no canary.
5. **Monitoring is own code:** a scheduled function, S3 and CloudWatch. Model Monitor and Clarify are closed to new customers; CloudWatch Evidently has ended. "Evidently" in a brief means the open-source library, for a CI report at most.
6. **The sandbox is a Lambda zip in a VPC without routes, with a role that can do nothing.** AgentCore Code Interpreter is a second backend behind a probe. An in-process sandbox is no boundary.
7. **One model in MUST items: `amazon.nova-lite-v1:0`, in-Region,** without log-probabilities. No EU inference profile, no Bedrock evaluation job, no built-in AgentCore evaluator.
8. **One queue for live model calls** (`ds-interfaces-v1.md`, section 9).
9. **No resource with an hourly fee;** a required check fails on one (A5).
10. **The results site is static,** built by Python into `docs/site/` and merged by pull request.

## A2. Account facts (eu-north-1, Free plan)

|Feature|What is known|Evidence|
|---|---|---|
|Free plan|Ends on 9 May 2027 or when credits run out; then the account closes. "Multi-Region or cross-Region features are not supported for any services"|read, M1|
|Lambda limits|Timeout up to 1,800 s (the lead read the timeout page on 24 Dec 2026; older pages say 900 s). Zip: 50 MB by direct upload, 250 MB unzipped with layers. "New AWS accounts have reduced concurrency and memory quotas", without numbers. Forum posts: 10 concurrent executions, 3,008 MB, reserved concurrency cannot be set|read [r05, r14], M1; numbers: snippet|
|Lambda in a VPC; tenant isolation mode|Documented; never tried here|read [r14]; check|
|SageMaker training|Default quota 0. Spot quota 4, but the account policy denies EC2 spot|read [r01]; check|
|SageMaker processing, `ml.t3.medium`|An AWS table says 4, a 2026 blog says 0|reports disagree; check|
|SageMaker Serverless Inference|5 endpoints and concurrency 10 in one AWS table, 50 and 500 in another. No data capture|reports disagree; check|
|Model Registry, Pipelines|Allowed. A version without a container image is optional in the API, untried. Only Lambda, Condition and RegisterModel steps avoid instance quotas|read [r01, r04, r17]; check|
|MLflow App|Listed for Stockholm, no extra charge, MLflow 3.16. Studio domain needed: unknown|read [r04]; check|
|Model Monitor, Clarify|Closed to new customers since 30 Jul 2026|read [r01, r18]|
|ECR, CodeDeploy, AWS Signer, AppConfig|On the Free plan service list. AppConfig experiments have an hourly fee (A6)|read [r09], M1; check|
|AgentCore Code Interpreter|Listed. The managed interpreter has no role. SANDBOX mode reaches S3, not PyPI. 2 vCPU, 8 GB|read [r03, r14]; check|
|AgentCore Evaluations|Listed. Built-in evaluators use cross-Region inference, no opt-out. Code-based (Lambda) evaluators stay in the Region|read [r03]; check|
|Other in-Region models (gpt-oss-20b, Qwen3 32B, others)|In the Region table. Free plan access and credit coverage: unknown. The Marketplace row of the service list says "Bedrock and Free only"|read [r02], M1; check|
|Log-probabilities|Nova Lite: none. gpt-oss-20b: documentation silent|read [r02, r08]; check|
|Bedrock evaluation jobs|No judge model in-Region|read [r02]|
|CloudWatch anomaly detection|The alarm creates the model; band after up to 3 hours, training up to 2 weeks; billed as 3 alarm metrics|read [r06, r11, r18]|
|Spend limit|Near the credit limit the account policy denies `lambda:InvokeFunction` and more: a late `AccessDenied` may be the budget|read [r06]|
|GitHub|Attestations are free for public repositories. `actions/deploy-pages` needs `pages: write` and `id-token: write`|read [r20], M1|

## A3. Day-0 probes (owner, `--region eu-north-1`)

"Go" means JSON came back; an empty list is fine. "No-go" means an access error that names a service control policy, or no endpoint. A list call shows the policy, not the right to create. Each brief adds calls in `brief-NN/probe.yaml`; `brief-16/tools/probe_ds.py` runs them and writes the results below.

```
aws lambda get-account-settings
aws service-quotas list-service-quotas --service-code lambda --query "Quotas[].[QuotaName,Value]"
aws ec2 describe-vpcs --query "length(Vpcs)"
aws bedrock list-foundation-models --by-inference-type ON_DEMAND --query "modelSummaries[].modelId"
aws cloudwatch describe-anomaly-detectors
aws service-quotas list-service-quotas --service-code sagemaker --query "Quotas[?Value>\`0\`].[QuotaName,Value,QuotaCode]"
aws service-quotas get-service-quota --service-code sagemaker --quota-code L-0CE343FE
aws service-quotas get-service-quota --service-code sagemaker --quota-code L-611FA074
aws sagemaker list-model-package-groups --max-results 1
aws sagemaker list-mlflow-apps
aws sagemaker list-monitoring-schedules
aws ecr describe-repositories
aws deploy list-applications
aws signer list-signing-platforms
aws lambda list-code-signing-configs
aws appconfig list-applications
aws bedrock-agentcore-control list-code-interpreters
aws bedrock-agentcore-control list-evaluators
aws service-quotas list-service-quotas --service-code bedrock-agentcore
```

`L-0CE343FE` is processing on `ml.t3.medium`; `L-611FA074` is training on `ml.m5.large`. Without an applied value, call `get-aws-default-service-quota`.

Create-and-delete tests. Tests 1 to 7 gate MUST items; the rest gate SHOULD items.

|#|Test|"Go" means|
|---|---|---|
|1|Lambda limits: a zip function with 2,048 MB and timeout 900 s; two published versions; an alias with `additional_version_weights`; 50 invocations|Both versions answer and the response names the executed version. Record the concurrency and memory limits, and the answer to reserved concurrency 1|
|2|Lambda in a VPC without routes (sketch c). From inside: a DNS lookup, a TCP connection to a public address, the metadata address, an S3 call|The invocation succeeds, 4 of 4 attempts fail, the log line arrives. If the function cannot be created, the Code Interpreter backend takes its place|
|3|S3 `put-object --if-none-match "*"` twice on one scratch key|The second call is refused (412 or 409)|
|4|DynamoDB conditional write twice on one key|`ConditionalCheckFailedException`|
|5|`set-alarm-state` on a test alarm wired as in sketch (b)|The target function logs the event; save its shape|
|6|One `Converse` call to Nova Lite; one that asks for log-probabilities through `additionalModelRequestFields`|An answer; no log-probabilities. Save both as fixtures|
|7|First OIDC token of each workflow, printed by `tools/oidc_env.sh`; one `actions/attest` step and `gh attestation verify`|`sub` and `job_workflow_ref` match the trust policy; verification passes|
|8|Signer: a Lambda signing profile, one signed zip, a code signing configuration with `Enforce`, then an unsigned zip|Lambda refuses the unsigned zip|
|9|CodeDeploy: one Lambda deployment with `LambdaCanary10Percent5Minutes`|It finishes; note any fee|
|10|SageMaker: a model package group; a version without `InferenceSpecification`; `Approved`; delete. Serverless quotas. One MLflow App by Terraform, one run through OIDC, destroy|Each call succeeds; quotas above 0|
|11|ECR: create a repository, push one image, delete. AppConfig: one hosted `AWS.AppConfig.FeatureFlags` profile|Both succeed|
|12|Code Interpreter: a session on the managed interpreter prints `sys.version` and the package list (under 0.01 USD)|Output comes back; commit the list|
|13|AgentCore Evaluations: one code-based evaluator; `Evaluate` on one span fixture|A label and a value|
|14|Other models: one `Converse` call each; for gpt-oss-20b one `InvokeModel` call with `logprobs`; one Cost Explorer call next day (0.01 USD)|An answer; the cost line shows the billing service and the credit|

## A4. Tool versions and measured package sizes

Lab settings: Terraform 1.17.0; AWS provider `>= 6.75.0, < 7.0.0`, locked at 6.75.0; Python 3.12.

Measured by M1 for Python 3.12 on `x86_64` (`pip install --platform manylinux_2_28_x86_64 --python-version 3.12 --only-binary=:all: --target`; imports tested on Python 3.12.3):

|Package set|Unpacked|Zipped|Note|
|---|---|---|---|
|`onnxruntime` 1.32.0, `numpy` 2.5.5|129 MB|42 MB|Serving, Brief 17|
|`numpy` 2.5.5, `pandas` 3.1.2, `scipy` 1.18.1, `statsmodels` 0.15.0|262 MB raw; 187 MB pruned|57 MB pruned|Prune: delete `tests` folders, `__pycache__`, `*.pyi`; strip symbols. Keep `statsmodels/datasets` (`statsmodels.api` imports it). Upload through S3|
|`numpy`, `scipy`|164 MB|not measured|Monitor of Brief 19|
|`scikit-learn` 1.10.0, `skl2onnx` 1.21.0, `onnx` 1.24.0, `onnxruntime`|299 MB|not measured|Training, runner only|

M1 parity test on Python 3.12 (a scaler with logistic regression; histogram gradient boosting with 50 iterations; 16 features, 6 classes, 1,000 rows): largest probability difference between scikit-learn and ONNX 3.3e-07 and 3.0e-07; labels equal 1,000 of 1,000; ONNX files of 1,186 and 685,210 bytes; the same ONNX bytes in 5 of 5 rebuilds on one machine. Other runner CPUs: check.

From the reports, measured on Python 3.13 (check on 3.12, then pin):

- Plain `xgboost` pulls a GPU library (463 MB): use `xgboost-cpu` or LightGBM 4.7.0 [r05].
- `pyiceberg[glue,pyarrow]` 0.12.0 is 279 MB: for a job, not a zip [r19].
- MLflow 3.19.0 refuses a `file:` store: use `sqlite:///`; set `MLFLOW_DISABLE_TELEMETRY=true` [r04].
- skops 0.16.0 and ONNX are non-pickle formats. picklescan 1.0.5 exits 2 on a clean joblib model: the format check is the gate, a scanner is a tripwire [r20].
- `actions/attest` (version 4) needs `id-token: write` and `attestations: write`. Verify with `gh attestation verify <file> -R <owner>/<repo> --signer-workflow <owner>/<repo>/.github/workflows/model-release.yml --source-ref refs/heads/main` [r20]. model-signing 1.1.1 needs `certifi` and `pyopenssl` added [r20].
- river 0.27.0 and Evidently 0.7.23 install. NannyML is stale; alibi-detect (Business Source licence) is banned [r18].
- `bedrock-agentcore` 1.18.1 or later; earlier versions had a command injection [r03, r14].
- Threat lists: OWASP Top 10 for LLM Applications 2026, OWASP Agentic Top 10 2026, OWASP ML Security Top 10 (2023 draft), MITRE ATLAS 2026.12 [r30].

## A5. Terraform notes and sketches

- `aws_lambda_function`, zip: `publish = true`; package from S3 above 50 MB; never `reserved_concurrent_executions`; `ignore_changes` where a release job replaces the package.
- `aws_lambda_alias`: `routing_config.additional_version_weights`. Two versions at most, both published, same role, never `$LATEST`. The split is by chance: small samples split unevenly. Provider 6.48.0 fixed a routing drift [r06].
- Alias metrics carry `FunctionName` and `Resource` (`<function>:<alias>`); `ExecutedVersion` separates the versions [r06, snippet]. Standard alarms are evaluated once a minute [r17].
- Anomaly band alarm: no `threshold`; `threshold_metric_id` and two `metric_query` blocks. No resource tracks the model [r06].
- A function in a VPC needs the network-interface actions on its role; destroy can wait 20 minutes [r14].
- `aws_signer_signing_profile` and `aws_lambda_code_signing_config` exist. A SageMaker model version has no resource: CI calls `CreateModelPackage` [r06].
- `aws_bedrockagentcore_code_interpreter`: no hyphen in the name; `network_configuration` is required [r06].
- Outside state after `destroy`: SageMaker model versions, the anomaly model, log groups made by Lambda, object versions. Write a teardown script and a leftover check.
- Guard list for the required check: NAT gateway, interface VPC endpoint, SageMaker endpoint with instances, MLflow tracking server, OpenSearch, SnapStart, customer KMS key, AppConfig experiment.

Sketches: parsed with python-hcl2 8.3.0 (syntax only), not checked by Terraform, never applied. Roles and variables are assumed; memory and timeout are left out.

```hcl
# (a) Lambda zip with a weighted alias. The release job publishes versions and moves the alias.
resource "aws_lambda_function" "model" {
  function_name = "rl-ds-model"
  role          = aws_iam_role.fn_model.arn
  runtime       = "python3.12"
  architectures = ["x86_64"]
  handler       = "b17_serve.handler.handler"
  s3_bucket     = var.registry_bucket
  s3_key        = var.bootstrap_package_key
  publish       = true
  lifecycle {
    ignore_changes = [s3_key, source_code_hash]
  }
}

resource "aws_lambda_alias" "live" {
  name             = "live"
  function_name    = aws_lambda_function.model.function_name
  function_version = aws_lambda_function.model.version
  lifecycle {
    ignore_changes = [function_version, routing_config]
  }
}

# (b) Alarm on the alias, with the rollback function as target.
resource "aws_cloudwatch_metric_alarm" "errors" {
  alarm_name          = "rl-ds-model-errors"
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  statistic           = "Sum"
  period              = 60
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  dimensions = {
    FunctionName = aws_lambda_function.model.function_name
    Resource     = "${aws_lambda_function.model.function_name}:live"
  }
}

resource "aws_cloudwatch_event_rule" "rollback" {
  name = "rl-ds-model-rollback"
  event_pattern = jsonencode({
    source        = ["aws.cloudwatch"]
    "detail-type" = ["CloudWatch Alarm State Change"]
    detail = {
      alarmName = [{ prefix = "rl-ds-model-" }]
      state     = { value = ["ALARM"] }
    }
  })
}

resource "aws_cloudwatch_event_target" "rollback" {
  rule = aws_cloudwatch_event_rule.rollback.name
  arn  = aws_lambda_function.rollback.arn
}

# (c) Function in a VPC without routes: no internet gateway, NAT gateway, endpoint or egress rule.
resource "aws_vpc" "sandbox" {
  cidr_block         = "10.52.0.0/24"
  enable_dns_support = false
}

resource "aws_subnet" "sandbox" {
  vpc_id     = aws_vpc.sandbox.id
  cidr_block = "10.52.0.0/26"
}

resource "aws_security_group" "sandbox" {
  name   = "rl-ds-sandbox"
  vpc_id = aws_vpc.sandbox.id
}

resource "aws_lambda_function" "sandbox" {
  function_name = "rl-ds-sandbox"
  role          = aws_iam_role.fn_sandbox.arn
  runtime       = "python3.12"
  handler       = "b20_exec.handler.handler"
  s3_bucket     = var.registry_bucket
  s3_key        = var.package_key
  vpc_config {
    subnet_ids         = [aws_subnet.sandbox.id]
    security_group_ids = [aws_security_group.sandbox.id]
  }
}
```

Notes. (a) The first package is a bootstrap zip. (b) Add an `aws_lambda_permission` for `events.amazonaws.com`. The event pattern is written from memory: confirm it with probe 5. The alarm watches the whole alias; an alarm for one version needs `ExecutedVersion` and is made by the release job. (c) A security group without rule blocks should lose the default egress rule: confirm in the plan. Whether `enable_dns_support = false` stops lookups from a function is unverified: the drill decides. The sandbox role allows network-interface actions and log writes, and denies everything else for requests that carry this function's `lambda:SourceFunctionArn` [r14; a design to test]. Data comes in the payload (6 MB) or in a layer, because the function cannot reach S3.

## A6. Prices used (estimates; check the price pages)

|Item|Price|Evidence|
|---|---|---|
|Nova Lite, in-Region|0.065 USD per million input tokens, 0.26 per million output tokens; 0.000228 USD for 2,500 input and 250 output tokens|third-party [r02, r29]|
|Lambda|0.0000166667 USD per GB-second, 0.20 USD per million requests (x86, US East). 1,000 predictions of 100 ms at 1,024 MB: about 0.0019 USD|read [r05, r29]|
|CloudWatch|10 custom metrics and 10 alarms free; then 0.30 and 0.10 USD a month; a band alarm counts as 3. `GetMetricData` is always charged: no polling loops|read [r06, r11, r18]; US prices|
|Step Functions|0.025 USD per 1,000 transitions; 4,000 free a month|read [r17]|
|Code Interpreter|0.0895 USD per vCPU-hour, 0.00945 per GB-hour|read [r03]|
|Never: MLflow tracking server; AppConfig experiment; SnapStart left on|14.40 USD a day; 21.60 USD a day; about 0.13 USD a day per GB|read [r04, r09, r05], computed|

|Brief|Call cap|Queue hours at 8 a minute|Planned USD|Cap USD|
|---|---|---|---|---|
|16|2,000|4.2|1.5|3|
|17|1,800|3.8|0.6|3|
|18|2,000|4.2|0.7|2|
|19|0|0|0.5|2|
|20|3,600|7.5|5.1|7|
|Shared: probes, idle cost for 136 days|||1.5 to 3|3|
|Reserve||||5|
|Total|9,400|19.6||25|

Planned amounts come from the research estimate for larger samples: read them as upper estimates. Never publish the credit balance.

## A7. Ten likely first errors

1. A third-party action (AWS credentials, Quarto, Pages) is blocked. Use `tools/oidc_env.sh`, GitHub-owned actions, or a pinned download with a checksum.
2. `id-token: write`, `boto3` or `AWS_*` in the required job. Keep live code outside `brief-NN/ci/offline.sh`.
3. Wheels locked for Python 3.13 or arm64. Lock for `cp312`, `manylinux`, `x86_64`, with hashes.
4. A zip over 250 MB unzipped, or over 50 MB by direct upload. Prune, strip, upload through S3.
5. `reserved_concurrent_executions` or a high `memory_size` on a new account. Set neither; 2,048 MB at most until probe 1 says more.
6. The model saved with `joblib`, or the file hash used as the reproducibility target. Use ONNX, fail on any pickle, compare `canonical_sha256`.
7. Terraform resets the alias weights or the code on the next apply. `publish = true` and `ignore_changes` as in sketch (a).
8. A role assumed from a second workflow file, or `StringLike` in the trust. One role per file; read the claims from the first token.
9. Labels leak through a file name, a prompt, a sandbox mount or a public seed. Opaque IDs, a separate label file, a holdout seed outside Git, a leak test.
10. Trials pooled as if they were tasks, or live runs that ignore the quota. Test that intervals are per task; take the lease, 8 calls a minute, resume from the result lines.
