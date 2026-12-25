# labsim

A seeded simulator with a published data-generating process. All data is synthetic. The names, fields
and the seed rule are those of `ds-interfaces-v1.md`, section 4.

| Module | Content |
|---|---|
| `core.py` | seed rule, IDs, line writer, manifest writer, validator |
| `triage.py` | family `triage`: process, public sets, holdout for the owner |
| `triage_rules.py` | fixed rule set, the baseline without a model |
| `leak.py` | leak test |
| `evalruns.py`, `build_evalruns.py` | family `evalruns`: outcomes of repeated trials |

Commands run in WSL, from `brief-16/`, with Python 3.12 and the packages of `requirements.txt`:

```bash
cd /mnt/c/pokusy/project52/brief-16
python -m labsim.triage check fixtures/labsim/v1/triage-v1 fixtures/labsim/v1/triage-llm-v1
python -m labsim.triage build <new folder> --generator-commit <40 hex> --frozen-at <UTC time>
python -m labsim.triage noise-table
```

`check` validates a set, rebuilds its public files from the seed 20270101 and compares the hashes. It
checks `tasks.holdout.ndjson` by its hash only. After the generator is committed,
`python -m labsim.triage stamp <set> --generator-commit <commit>` writes that commit into the manifest;
`taskset_sha256` does not change, because `SHA256SUMS` leaves the manifest out.

`validate_taskset(folder, allow_missing=("data/*",))` accepts a set whose listed rows are not in Git, such
as `stream-v1`.

## The process of the family triage

`dgp.yaml` of each set holds every number. For one group:

1. A class is drawn from the priors, and a confuser class from a table per class.
2. The difficulty is Beta(2,2). It moves the ten signals from the prototype of the class towards that of
   the confuser; difficulty 1 is the midpoint. An ambiguous group (5 in 100) lies at the midpoint
   whatever its difficulty is, so the class and its confuser fit its signals equally well.
3. Normal noise is added per group (standard deviation `sd_group`) and per variant (`sd_variant`).
4. The fingerprint `f_01` to `f_06` is normal noise per group with a small change per variant. Service and
   time are drawn without looking at the class. The summary is made from the signals of the line alone.
5. `label_observed` is replaced by one of the five other classes for 5 in 100 tasks, per task.

Both sets use the same process, so the counts of a system can be read side by side.

**`bayes_p`** is the largest posterior probability of `label_observed`, given `x_01` to `x_10` of the line
and the process above. `observed_posterior` computes it: the normal density is integrated over the
difficulty on a midpoint grid of 200 points and summed over the confusers; the prior gives the posterior of
the class, and the label noise mixes it. No other field of a line depends on the class. The value holds for
one line on its own: a system that recognises a group from its training variants can do better on `train`,
which is what the leakage drill of Brief 17 shows.

## Choice of the noise

Printed by `python -m labsim.triage noise-table` on 4,000 scratch tasks per row, which belong to no
frozen set. Both columns of failures are counted against `label_observed`.

| `sd_group` | Rules fail | Bayes rule fails | Mean `bayes_p` |
|---|---|---|---|
| 0.8 | 1,374 of 4,000 | 870 of 4,000 | 0.790 |
| **1.0** | 1,634 of 4,000 | 1,102 of 4,000 | 0.735 |
| 1.2 | 1,887 of 4,000 | 1,310 of 4,000 | 0.681 |
| 1.4 | 2,080 of 4,000 | 1,499 of 4,000 | 0.633 |
| 1.6 | 2,246 of 4,000 | 1,688 of 4,000 | 0.591 |

The choice is 1.0. The rules fail on about 4 in 10 tasks, clearly but not absurdly: they are right far more
often than the largest class would be. There is room between them and the best reachable result, and that
result fits the 0.71 that Brief 17 expects from a model on fresh groups. The prototypes, the confusers and
the rules were written before the first run and not changed after it. The expected pass rates of the live
comparison of Brief 16 played no part. `dgp.yaml` states on how many tasks of each public split the rules
fail (`rules_check`), counted by the generator.

## Leak test

`leak_findings` looks for a class name in text, IDs and file names, for a key order that differs, and for a
dependence between the class and the characters of the IDs, service, split, time, duration, row order or
fingerprint. The tests plant six leaks and a file name, and each is found. A test also rebuilds every
summary from the signals of its line.

The signals themselves tell the class in part; that is their purpose. Whoever knows the public process can
compute the posterior of a holdout task from its line, but no more: `x_01` to `x_10` carry noise from two
generators with separate seeds, the class comes from a third, and all of them derive by SHA-256 from a
second seed of at least 128 random bits.

## Holdout: runbook for the owner

Only the owner does this, outside any session, in an own clone that no session can read. The generator
never takes the seed from an argument or an environment variable, prints only counts and hashes, and
refuses to write labels or read a seed file inside a Git work tree. It does not overwrite labels.

Prepare the clone (outside `/mnt/c/pokusy/project52`), the environment and a private folder:

```bash
git clone https://github.com/pdobesh/project52.git ~/holdout-clone
cd ~/holdout-clone
git switch -c b16-holdout
python3.12 -m venv ~/holdout-venv
~/holdout-venv/bin/pip install --require-hashes --no-deps -r brief-16/requirements.txt
mkdir -m 700 ~/holdout-private ~/holdout-trial
```

Rehearse with a throwaway seed on a copy of the set:

```bash
cd ~/holdout-clone/brief-16
cp -r fixtures/labsim/v1/triage-v1 ~/holdout-trial/set
mkdir ~/holdout-trial/labels
(umask 077; ~/holdout-venv/bin/python -c "import secrets; print(secrets.token_hex(16))" \
  > ~/holdout-trial/s.txt)
~/holdout-venv/bin/python -m labsim.triage holdout ~/holdout-trial/set \
  --labels-dir ~/holdout-trial/labels --seed-file ~/holdout-trial/s.txt
~/holdout-venv/bin/python -m labsim.triage check ~/holdout-trial/set
```

Then with the real seed: 16 bytes from the generator of the system, written as 32 hexadecimal digits.

```bash
cd ~/holdout-clone/brief-16
(umask 077; ~/holdout-venv/bin/python -c "import secrets; print(secrets.token_hex(16))" \
  > ~/holdout-private/s.txt)
~/holdout-venv/bin/python -m labsim.triage holdout fixtures/labsim/v1/triage-v1 \
  --labels-dir ~/holdout-private --seed-file ~/holdout-private/s.txt
~/holdout-venv/bin/python -m labsim.triage check fixtures/labsim/v1/triage-v1
git status --short
```

Without `--seed-file` the program asks for the seed twice in a hidden prompt.

`git status` must show three paths and no more: `tasks.holdout.ndjson` (new), `manifest.json` and
`SHA256SUMS` (changed). They go into the pull request. `s.txt` and `labels.holdout.ndjson` stay in
`~/holdout-private`; keep a copy of both in a password manager or on an encrypted disk, and never paste
them into a session. When Brief 18 has created the holdout bucket, compare the hash before the upload:

```bash
sha256sum ~/holdout-private/labels.holdout.ndjson
grep holdout_labels_sha256 ~/holdout-clone/brief-16/fixtures/labsim/v1/triage-v1/manifest.json
```

The holdout changes `taskset_sha256` of `triage-v1`. Briefs 17 and 18 pin the hash after this step.
