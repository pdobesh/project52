"""Kill-switch check (run by the owner under rl-ds-operator, plan step after 14).

Turns /rl/ds/model/enabled off, calls live once a second until the rules answer, and
always turns the switch on again.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from b17_release.common import ALIAS, FUNCTION, Clock, InvokeError, iso  # noqa: E402

PARAMETER = "/rl/ds/model/enabled"
LIMIT_S = 10
MAX_S = 30


def _fallback(lambda_, task):
    rows = lambda_.invoke(FUNCTION, ALIAS, {"source": "replay", "tasks": [task]})["results"]
    return rows[0]["fallback"]


def run(lambda_, ssm, task, clock):
    """ssm is a boto3 SSM client or a fake with put_parameter."""

    def switch(value):
        ssm.put_parameter(Name=PARAMETER, Value=value, Type="String", Overwrite=True)

    if _fallback(lambda_, task) is not False:
        raise RuntimeError("the model does not answer before the drill; nothing changed")
    result = {"started_at": iso(clock.now()), "seconds_to_fallback": None, "calls": 0,
              "errors": 0, "limit_s": LIMIT_S}
    try:
        switch("false")
        off = clock.now()
        while (clock.now() - off).total_seconds() <= MAX_S:
            result["calls"] += 1
            try:
                answered_by_rules = _fallback(lambda_, task)
            except InvokeError:
                result["errors"] += 1
                answered_by_rules = False
            if answered_by_rules:
                result["seconds_to_fallback"] = (clock.now() - off).total_seconds()
                break
            clock.sleep(1)
    finally:
        switch("true")
    seconds = result["seconds_to_fallback"]
    result["passed"] = seconds is not None and seconds <= LIMIT_S
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tasks", help="tasks.ndjson; the first line is sent")
    parser.add_argument("--out", default=str(ROOT / "results" / "detail" / "b17-switch.json"))
    args = parser.parse_args(argv)
    out = Path(args.out)
    if out.exists():  # an earlier result, a failed one too, stays
        print(f"{out.name} exists: give another --out; nothing changed", file=sys.stderr)
        return 2
    with open(args.tasks, encoding="utf-8") as handle:
        task = json.loads(handle.readline())

    import boto3

    from b17_release.clients import Lambda

    result = run(Lambda(), boto3.client("ssm", region_name="eu-north-1"), task, Clock())
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8",
                   newline="\n")
    print(json.dumps(result, sort_keys=True))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
