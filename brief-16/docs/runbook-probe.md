# Runbook: the probe

Only the owner runs these commands. Everything is WSL bash and starts at the root of the checkout. Region:
`eu-north-1`. "Go" means that JSON came back; an empty list is fine. "No-go" means an access error that names a
service control policy, or no endpoint. The order of the first push, the environments and the bootstrap is in
`runbook-first-push.md`.

|When|Profile|What|
|---|---|---|
|any time|`tf-admin`|test 2 by hand, as in the appendix of `brief-20/PLAN.md`|
|wave 1, before the bootstrap|`tf-admin`, only reads|the 19 commands below and the Bedrock quotas|
|first run of each workflow|GitHub Actions|test 7, claims of the token|
|wave 2, after `16-base`|`rl-ds-operator`|tests 1, 3, 4, 5 and the own tests of the briefs|
|after `16-base`|`evals-live.yml`|suite `b16-probe`: test 6 and two calls with a tool|

## Prepare once

The probe runs with Python on Windows, because the sign-in is there.

```bash
cd /mnt/c/pokusy/project52
py.exe -3.12 -m venv .venv
.venv/Scripts/python.exe -m pip install --require-hashes --no-deps -r brief-16/requirements-live.txt
```

## See what would be sent

Sends nothing and needs no sign-in. The list shows every request, who asked for it, and the marks `WRITES`, `COSTS`
and `SHOULD`.

```bash
cd /mnt/c/pokusy/project52
.venv/Scripts/python.exe brief-16/tools/probe_ds.py
.venv/Scripts/python.exe brief-16/tools/probe_ds.py --wave 2
```

## Wave 1

```bash
cd /mnt/c/pokusy/project52
WSLENV=AWS_PROFILE AWS_PROFILE=tf-admin .venv/Scripts/python.exe brief-16/tools/probe_ds.py --wave 1 --run
```

## Wave 2

Creates and deletes test resources and costs less than a cent per test. Without the two `--allow` flags such a test
is listed as "not run".

```bash
cd /mnt/c/pokusy/project52
WSLENV=AWS_PROFILE AWS_PROFILE=rl-ds-operator .venv/Scripts/python.exe brief-16/tools/probe_ds.py \
  --wave 2 --run --allow-writes --allow-costs
```

A test that needs a built package is listed as "not run" with the name of the file until you have built it. A test
does not start when a resource of the same name is already there: the tool deletes only what the same run created.

One test only: add `--test a3-4`. A test marked `SHOULD` runs only when it is named like this.

## After a run

- The results are in `brief-16/handover/probe/wave-<n>-<date>.json`, masked. A second run on the same day writes
  `-2`; a failed run stays. Never edit the file.
- A line `NOT DELETED` and the field `leftovers` name what the cleanup could not remove. Delete it by hand, then run
  the test again. The exit code is 1 in that case and after an error.
- "No-go" is a result, not a failure of the tool: it goes to the brief that asked.
- The files are committed after the security gate.

## The 19 Day-0 commands by hand

`probe_ds.py --wave 1` sends the same requests. Use the commands when the tool cannot run. Do not save their raw
output in the repository: a name or an ARN in it can hold the account ID.

```bash
cd /mnt/c/pokusy/project52
day0() { WSLENV=AWS_PROFILE AWS_PROFILE=tf-admin aws.exe "$@" --region eu-north-1 --no-cli-pager; }

day0 lambda get-account-settings
day0 service-quotas list-service-quotas --service-code lambda --query 'Quotas[].[QuotaName,Value]'
day0 ec2 describe-vpcs --query 'length(Vpcs)'
day0 bedrock list-foundation-models --by-inference-type ON_DEMAND --query 'modelSummaries[].modelId'
day0 cloudwatch describe-anomaly-detectors
day0 service-quotas list-service-quotas --service-code sagemaker \
  --query 'Quotas[?Value>`0`].[QuotaName,Value,QuotaCode]'
day0 service-quotas get-service-quota --service-code sagemaker --quota-code L-0CE343FE
day0 service-quotas get-service-quota --service-code sagemaker --quota-code L-611FA074
day0 sagemaker list-model-package-groups --max-results 1
day0 sagemaker list-mlflow-apps
day0 sagemaker list-monitoring-schedules
day0 ecr describe-repositories
day0 deploy list-applications
day0 signer list-signing-platforms
day0 lambda list-code-signing-configs
day0 appconfig list-applications
day0 bedrock-agentcore-control list-code-interpreters
day0 bedrock-agentcore-control list-evaluators
day0 service-quotas list-service-quotas --service-code bedrock-agentcore
```

`L-0CE343FE` is processing on `ml.t3.medium`, `L-611FA074` training on `ml.m5.large`. Without an applied value ask
for the default; the tool does this by itself:

```bash
day0 service-quotas get-aws-default-service-quota --service-code sagemaker --quota-code L-0CE343FE
```
