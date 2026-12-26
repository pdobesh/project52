# Analysis plan of Brief 19: status

**Status: tagged and scored (2026-12-26).** `analysis-plan-v1.yaml` is filled, the model, the reference summary and
the thresholds are recorded (calibration on `control_a`), and the owner's decisions A to C of `PLAN.md`
are recorded. The tag `plan-b19-v1` is recorded in `../validation/plan-tag-v1.json`;
`control_b` and `drift` were scored once and are not scored again. `stream-v1` is frozen
(`../fixtures/labsim/v1/stream-v1/manifest.json`). The status is kept here, outside the hashed plan.

```bash
cd /mnt/c/pokusy/project52/brief-19
PYTHONPATH=. ~/.venvs/project52/bin/python -m b19_score.planfile check    # unfilled fields, mismatches
PYTHONPATH=. ~/.venvs/project52/bin/python -m b19_score.planfile sha256   # plan_sha256
```

## Form of the plan file

The file is kept in canonical form, so the SHA-256 of its bytes is `plan_sha256`; it holds no comments.
After an edit run `python -m b19_score.planfile format`. What the comments would say:

- `thresholds_sha256` is also the `config_hash` of every result row.
- `correct_channels` is judged for `data-drift` and the baselines only. `manifest_channel` is `channel` of the
  injection manifest. For `broken_feature`, `zero_or_missing` counts only with `detail_feature` equal to
  `manifest_channel` (decision A in `PLAN.md`; random level 2 of 12); the strict count of `manifest_channel`
  alone is printed beside. An empty list means the type is not judged.
- Window: processed batches onset to onset + horizon - 1. An accuracy alarm of rank 1 to 3 rests on data
  before the onset and is false. An alarm before the onset is false, is reported apart and neither cancels nor
  replaces a detection. A detector resets after an alarm and is not touched at the onset.

## Before the tag

1. The security gate has passed, the commit is on `main`, pushed on the owner's word, and `ci` is green.
2. `planfile check` prints "the plan is complete and matches the files".
3. The owner reads the budget, the horizon, the matrix, `correct_channels` and the rule for accuracy alarms
   of rank 1 to 3; `error_after_concept_swap` is at least 0.34.
4. Nobody has scored `control_b` or `drift`, and no drill has run.

## Tag (owner only)

The tag is annotated, on a commit of `main` that is on GitHub, and its message holds `plan_sha256=<hash>`.
An annotated tag publishes the tagger address, so the first command checks that it is the noreply one
without printing it.

```bash
cd /mnt/c/pokusy/project52
git.exe config user.email | grep -q 'users.noreply.github.com' && echo noreply-ok
git.exe fetch origin
git.exe status -sb | head -n 1
hash=$(cd brief-19 && PYTHONPATH=. ~/.venvs/project52/bin/python -m b19_score.planfile sha256)
echo "$hash"
```

Go on only with `noreply-ok`, a `main` that is neither ahead of nor behind `origin/main`, and a hash of 64
hex characters.

```bash
cd /mnt/c/pokusy/project52
git.exe tag -a plan-b19-v1 -m "plan_sha256=$hash"
git.exe cat-file -t refs/tags/plan-b19-v1
git.exe push origin plan-b19-v1
git.exe ls-remote --tags origin plan-b19-v1
```

Check: `cat-file` prints `tag`, and `ls-remote` lists the tag. A pushed tag is not moved; a later change of
the plan is a new version with its own tag (`deviations.md`).

## After the tag

The order (record of the tag, scoring, verify, drill log, commit, drills, teardown) is in
`../handover/README.md`, from step 3. The record is `validation/plan-tag-v1.json`, written by
`python -m b19_score.tag_record`. The code that decides an alarm and counts it is hashed in the plan and
does not change after the tag.

## Not built

A check of the tag in `ci/offline.sh` (tag missing while results exist, moved tag, rows older than the tag).
`require_tag` guards a local scoring run and `tools/drill.py prepare` only.
