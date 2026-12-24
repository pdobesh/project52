# Brief 17: Model release path with a measured rollback

Read `CLAUDE.md`, `docs/lab-settings.md`, `ds-interfaces-v1.md` and `reference-ds-stack.md` before you write code.

## Goal

A small classifier for the simulated triage tasks travels from a pinned data snapshot to a served version on one release path: training in GitHub Actions, an ONNX artefact with a manifest and an attestation, a registry of record, a human approval, a gate on golden requests, a weighted alias on replayed requests and an automatic rollback. The path is rehearsed with planted bad releases, and each rehearsal is timed. A scoreboard of majority class, rules, model, Nova Lite and cascade comes second.

## What it proves

Release engineering for a model on AWS with Terraform and GitHub Actions through OIDC, without stored keys: a registry with approval, an attested and verified artefact, a canary on replayed requests, a rollback triggered on purpose and measured, a kill switch with a rule fallback. It answers LLM04 Supply Chain and LLM05 Data and Model Poisoning of the OWASP Top 10 for LLM Applications 2026, MITRE ATLAS AML.T0010 with the mitigations "code signing" and "verify ML artifacts", and the AWS Well-Architected advice to change deployments through a pipeline and to trigger a rollback deliberately.

## Size

Two sessions of about five hours. Session A: one model through the whole path on a stub. Session B: frozen task set, gate, drills, scoreboard. Live calls: at most 1,800. Planned cost about 0.6 USD (estimated from third-party token prices), cap 3 USD.

## Day-one inputs

- The schemas of `ds-interfaces-v1.md`: task set, task and label lines, `predictions-v1`, `inference-log-v1`, `eval-result-v1`, the example case of `stats-golden-v1`, `model-manifest/v1`, `data-snapshot/v1`.
- An own stub, `brief-17/tests/fixtures/triage-stub/`: 60 generated cases in 15 groups, built with the seed rule by `brief-17/tests/make_stub.py`.
- Results of Briefs 5 and 10 are not used here; the rules arm is new code for the `labsim` features.
- Later, from Brief 16: `brief-16/fixtures/labsim/v1/triage-v1/`, `brief-16/fixtures/labsim/v1/triage-llm-v1/` and `brief-16/contracts/stats-golden-v1.json`. Re-pin the hashes in `brief-17/config/tasksets.lock.json`.
- Later, from Brief 18: the holdout score of the released model in `brief-18/results/`. This brief never reads the holdout labels.

## Session A: one release, end to end

0. **Probe and permissions.** `brief-17/probe.yaml` lists tests 1, 3, 4, 5 and 7 of `reference-ds-stack.md`, and tests 8 to 10 for the SHOULD items. Hand in `brief-17/bootstrap/roles.yaml` and one template per role in `brief-17/bootstrap/policies/`:
   - `rl-ds-ci-train`: write-once `snapshots/` and `models/` in the bucket `rl-ds-registry`; version items in the table `rl-ds-registry`.
   - `rl-ds-ci-release`: read `models/`; write `releases/`, `labels/`, `release-log/`; publish, invoke and move the alias on `rl-ds-model`; alias items; alarm state.
   - `rl-ds-fn-model`: logs, `inference-log/`, the parameter `/rl/ds/model/enabled`.
   - `rl-ds-fn-model-rollback`: the alias `live`, the alias item, logs.
   - Parts for `rl-ds-ci-plan` and `rl-ds-ci-apply` as `<role>.brief-17.json.tftpl`. `rl-ds-ci-eval` needs no part.
1. **Snapshot.** `brief-17/b17_data/snapshot.py` turns a task set into one file per split and a `data-snapshot/v1` manifest. It fails when `group_overlap` is not 0. The snapshot is stored write-once under `snapshots/<snapshot_id>/`.
2. **Baselines first.** Majority class. Rules in `brief-17/b17_rules/`: fixed thresholds on `x_01` to `x_10`, committed before any model is trained; they may answer `abstain`. The noise settings are published in `dgp.yaml`; the README states on how many tasks the rules fail.
3. **Model.** scikit-learn on the runner: a scaler with logistic regression, then histogram gradient boosting. Inputs: `x_01` to `x_10`, `f_01` to `f_06`, `service`. Tuning is nested in group-wise 5-fold cross-validation. Train and grade on `label_observed`; print the ceiling from `bayes_p`.
4. **Export and gates.** `skl2onnx` writes `model.onnx`. Parity gate: on every test row the labels are equal and no probability differs by more than 1e-5. No-pickle gate: the build fails on any pickle or joblib file. `canonical_sha256` hashes the rounded parameters in a fixed order.
5. **Manifest and registry.** Write `model-manifest/v1`; its JSON Schema and that of `data-snapshot/v1` go to `brief-17/contracts/`. Upload model and manifest to `models/<model_id>/<artefact_sha256>/` with `If-None-Match`. Put the item `version#<artefact_sha256>` with status `candidate`. These files, the item and a Git tag are the registry of record.
6. **Serving function** `brief-17/b17_serve/`: `onnxruntime` and `numpy` only. It takes a batch of task lines, compares the digest of `model.onnx` with the manifest at start and writes one `inference-log-v1` object per invocation. If the digest differs, or `/rl/ds/model/enabled` is not `true` or unreadable (cache at most 10 seconds), the rules answer and `fallback` is true.
7. **Stack** `brief-17/infra/17-serve/`: `rl-ds-model` with `publish = true` and the alias `live`; `rl-ds-model-rollback`; the alarms `rl-ds-model-errors` and `rl-ds-model-duration` on the alias; one EventBridge rule on their state change with the rollback function as target; the parameter; log groups with retention. Terraform ignores later changes of code and alias.
8. **Workflow** `.github/workflows/model-release.yml`, owned by this brief (tell the Brief 16 session), started by hand. Job `train` assumes `rl-ds-ci-train`, runs steps 1 to 5 and attests model and manifest with `actions/attest`. Job `release` waits for the environment `ds-release`, assumes `rl-ds-ci-release`, runs `gh attestation verify` with `--signer-workflow` and `--source-ref refs/heads/main`, compares `artefact_sha256`, stores a reproducible zip under `releases/`, publishes a version and moves the alias.
9. **Rollback function.** On an alarm event it clears the weights of `live`; if there are none, it points `live` to `previous_version` from the alias item. It logs one line with the time.
10. **Skeleton demo.** One workflow run on the stub: train, approval, release, 10 replayed requests through `live`. It prints the `ev:model` ID, the version number and the key of the inference-log object.

## Session B: gate, drills and scoreboard

11. **Frozen data.** Switch to `triage-v1`, re-pin its hash, build the snapshot, train again.
12. **Release plan** `brief-17/plan/release-plan-v1.yaml`, pre-specified, hashed and tagged before the first drill: golden list, gate rule, weight, replay size, alarm thresholds, drill catalogue. Its hash is in every result line.
13. **Golden gate.** `brief-17/handover/golden-ids-v1.txt` holds 200 tasks drawn by the seed rule from `calibration`. The release job sends them straight to the new version before it gets any weight. Reject on any invocation error, or when the correct answers number at most k, the largest k with P(Bin(200, p0) <= k) <= 0.01; p0 is the share correct of the approved model on the other 800 calibration tasks. Example: with p0 at 170 of 200, reject at 157 or fewer. A healthy model is then rejected in about 1 release of 100; a fall to 140 of 200 is caught in 997 of 1,000 releases, a fall to 150 of 200 in 89 of 100. Fifty golden requests would catch the first fall in only 55 of 100. The gate has now used the labels of these 200 tasks, so Brief 18 leaves them out of its certificate.
14. **Canary on replayed requests.** The alias gives the new version a weight of 0.10. `brief-17/b17_release/replay.py` sends 600 labelled, synthetic requests from `test`, one task per invocation. The new version answers about 60 of them (48 to 72 in nine of ten runs). The job writes the delayed labels to `labels/`, waits three minutes for the alarms, then moves `live` to the new version and updates the alias item. If the weight is gone, it records a rollback and fails.
15. **Rollback drill.** Mode `drill` runs, after one approval, 12 planted bad releases and 4 good ones in random order. Three faults, four runs each:
    - silently worse (trained on shuffled labels): should stop at the gate;
    - slow (two seconds per request): should trip the duration alarm;
    - fails on an unknown `service` value, which a good model must ignore; the replay adds 60 such requests, so at least one reaches the new version in 998 of 1,000 runs: should trip the error alarm.
    Record per run where it stopped and the columns of the table in step 18.
16. **Tamper and rebuild drills.** Five artefacts: a flipped byte, no attestation, attested by another workflow or branch, a swapped file under the right name, a pickle. All five must be refused before load; the offline part runs in `brief-17/ci/offline.sh` with a saved bundle. Rebuild: five builds from one commit and snapshot; report in how many `canonical_sha256` is equal.
17. **Scoreboard.** Majority, rules, model and cascade on `test` of `triage-v1`. Nova Lite on the 200 `test` tasks of `triage-llm-v1` with 3 trials, through `brief-17/evals/run_live.sh scoreboard` and the shared queue; every arm is also scored on these 200 tasks for paired differences. The cap is 1,800 calls, prompt development on the 60 `development` tasks included. The cascade threshold comes from `calibration`; compare with random deferral at the same escalation rate. Print the leakage table: one model with random folds, group folds and fresh groups.
18. **README.** First the release-path table:

    |Planted fault|Runs|Stopped at the gate|Rolled back by an alarm|Not stopped|Seconds to alarm (median, range)|Seconds from alarm to alias|Replayed requests answered by the bad version|
    |---|---|---|---|---|---|---|---|

    Footer: "Requests are replayed, not real. Twelve drills are too few for a rate: 12 of 12 stopped still allows a miss in about 1 release of 5."

    Then four measured lines: time from approval to full weight; rebuilds equal; good releases wrongly stopped; cost per release and per idle day. Then the scoreboard:

    |Arm|Correct k of n|Exact interval|Paired difference to rules|Escalated|Wrong among non-escalated|USD per 1,000|p95 ms|
    |---|---|---|---|---|---|---|---|

    Footer: "Tasks are simulated; the order of the arms depends on the published noise settings. LLM rows rest on 200 tasks."
19. **Closing files.** `brief-17/DECISIONS.md` (what the coding agent wrote, what the owner reviewed or changed, alternatives rejected), `brief-17/TALK.md` and `brief-17/validation/claims.yaml` (requirement, risk, test, evidence path).

## Hand-ins

- Shared files: `brief-17/ci/offline.sh`; `brief-17/bootstrap/roles.yaml` and `brief-17/bootstrap/policies/`; `brief-17/infra/17-serve/`; `brief-17/probe.yaml`; `brief-17/evals/run_live.sh`; `.github/workflows/model-release.yml`.
- Brief 18: `brief-17/handover/predictions-v1.ndjson` (`predictions-v1`: the arms `majority`, `rules` and `model` on `calibration` and `test` of both task sets and on the `holdout` task lines of `triage-v1`, which are public; the arm `llm` only on `test` of `triage-llm-v1`), `brief-17/handover/golden-ids-v1.txt`, the registry item `alias#live`.
- Brief 19: `brief-17/handover/inference-log-sample-v1.ndjson` (`inference-log-v1`) and the live prefix `inference-log/`.
- Brief 16: `brief-17/results/*.ndjson` (`eval-result-v1`) and `brief-17/validation/claims.yaml`.

## SHOULD

- AWS Signer and a Lambda code signing configuration in `Enforce` mode, after probe 8: Lambda itself then refuses an unsigned zip.
- CodeDeploy with `LambdaCanary10Percent5Minutes` as a second way to shift the weight, after probe 9; the job starts the deployment.
- SageMaker Model Registry as a mirror with approval status, after probe 10.
- A selection table: the best of 30 equal models looks 5.6 points better on 200 validation rows, 1.2 points on 5,000.
- A model card, `brief-17/docs/model-card.md`: intended use, acceptance criteria fixed before testing, data independence, monitoring.

## OPTIONAL

- One SageMaker Serverless Inference endpoint as a cost and latency comparison, if the quota probe passes; destroy it the same day.
- A data snapshot as an Iceberg tag. An MLflow App as a view of the runs.

## Known pitfalls

- A weighted alias holds two published versions at most, with the same role, never `$LATEST`. The split is by chance: a small replay says nothing.
- Standard alarms are evaluated once a minute: detection takes a minute or more, the alias move seconds. Report the two times apart.
- Terraform and the release job both touch the function. Without `ignore_changes` the next apply undoes a release.
- A new account may refuse reserved concurrency and high memory: check with the probe; the kill switch stays in SSM.
- A file hash is a poor reproducibility target: runner CPUs differ. A sandbox test gave equal ONNX bytes in 5 of 5 rebuilds, on one machine only.
- The training stack does not fit a zip (299 MB). The function gets `onnxruntime` and `numpy` (129 MB); every feature step lives in the ONNX graph.
- Random folds put variants of one scenario on both sides: expect about 0.90 with random folds against 0.71 with group folds.
- Nova Lite has no structured output: force one tool with an enum argument, validate in code, count violations. Live calls run between sessions.
- An attestation shows where a file was built, not that its training data was clean. Pickle formats run code on load: gate on the format, not on a scanner.

## Steps for the owner

- Merge the permissions hand-in, apply the bootstrap, create the environment `ds-release` with yourself as reviewer, apply `17-serve`, run the probe.
- Review the rules and approve `brief-17/plan/release-plan-v1.yaml`; tag the commit.
- Start `model-release.yml` for the demo, the first release and the drill; approve each in `ds-release`.
- Start `evals-live.yml` for this brief between the sessions.
- Tag the released model. Destroy `17-serve` when the evidence is saved.

## Acceptance checks

- CI is green without AWS credentials: unit tests, parity, no-pickle gate, group-overlap test, schema validation of fixtures and hand-over files, Terraform tests, the offline tamper drill with 5 of 5 refused.
- One release on `triage-v1` passed training, approval, gate, weight 0.10 and full weight. The manifest, the verification output, the version number and the `ev:model` ID are saved.
- The drill table rests on 16 saved runs: 12 planted bad releases and 4 good ones.
- A second upload to the same artefact key is refused, and the alias item changes only by a conditional update. Both outputs are saved.
- With the switch off, the function answers with the rules and `fallback` true within 10 seconds.
- The scoreboard shows every arm with counts, exact intervals, the leakage table and the footer. The rebuild count is stated.
- The budget item shows at most 1,800 live calls. After `terraform destroy` a script lists what is left.

## Out of scope

SageMaker training and endpoints with instances. Fine-tuning. A feature store. Drift detection (Brief 19). The automate-or-escalate rule and the holdout (Brief 18). Real incident data. Promotion across accounts.

## Understanding check

1. A new model file appears in the bucket without a release. Name every control that keeps it from answering requests, in order.
2. Why does the gate use 200 golden requests and not 50, and what can it still not see?
3. "The rollback took N seconds." Which part is the alarm and which is the alias? Which one can you shorten, and how?
4. Why is accuracy from random folds higher than from group folds, and which one do you report?
5. The model and Nova Lite differ by 6 points on 200 tasks. What do you write in the README, and why?
