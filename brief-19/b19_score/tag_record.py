"""`python -m b19_score.tag_record`: writes validation/plan-tag-v1.json after the owner has tagged.

The record holds the tag name, its commit, the tagging time in UTC and the plan hash. It holds no name
and no e-mail address of the tagger. Nothing is written when the tag does not pass the check of planfile.
"""

import datetime
import json
import subprocess

from b19_score import planfile

RECORD = "validation/plan-tag-v1.json"


def record(root=planfile.ROOT):
    digest = planfile.require_tag("control_b", verify=True, root=root)

    def git(*args):
        return subprocess.run(["git", "-C", str(root), *args], check=True,
                              capture_output=True, text=True).stdout.strip()

    ref = f"refs/tags/{planfile.TAG}"
    seconds = int(git("for-each-ref", "--format=%(taggerdate:unix)", ref))
    tagged = datetime.datetime.fromtimestamp(seconds, datetime.timezone.utc)
    return {"schema": "b19-plan-tag/v1", "tag": planfile.TAG, "commit": git("rev-parse", ref + "^{commit}"),
            "tagged_at": tagged.strftime("%Y-%m-%dT%H:%M:%SZ"), "plan_sha256": digest}


def main():
    path = planfile.ROOT / RECORD
    with open(path, "x", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(record(), sort_keys=True, indent=1) + "\n")
    print(RECORD)


if __name__ == "__main__":
    main()
