"""Read the call counter of Brief 18 in `rl-ds-budget` and save it as evidence. Reads one item, writes nothing in AWS.

    python ops/read_budget.py [--out results/detail/b18-budget.json]

Run from brief-18/ after the last live run, by the owner with the operator profile (or with `claude-ro`, if that
identity may read the table). Without an item, or with one that holds no count, nothing is written.
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

REGION = "eu-north-1"
TABLE = "rl-ds-budget"
KEY = {"budget_id": {"S": "brief-18"}}  # the item that brief-16/evalqueue/aws.py counts into
OUT = Path(__file__).resolve().parents[1] / "results" / "detail" / "b18-budget.json"


def make_client():
    import boto3

    return boto3.client("dynamodb", region_name=REGION)


def read_calls(client) -> int:
    item = client.get_item(TableName=TABLE, Key=KEY, ConsistentRead=True).get("Item")
    if not item or "calls" not in item:
        raise LookupError("the table holds no count for brief-18")
    return int(item["calls"]["N"])


def main(argv=None, client=None, now=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args(argv)
    try:
        calls = read_calls(client or make_client())
    except LookupError as error:
        print(f"read_budget: nothing written: {error}", file=sys.stderr)
        return 1
    except Exception as error:  # messages of AWS carry the account ID: only the code is shown
        code = getattr(error, "response", {}).get("Error", {}).get("Code") or type(error).__name__
        print(f"read_budget: nothing written: {code}", file=sys.stderr)
        return 1
    moment = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    body = json.dumps({"calls": calls, "read_at": f"{moment:%Y-%m-%dT%H:%M:%SZ}"}, indent=2, sort_keys=True) + "\n"
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(body.encode("utf-8"))
    print(f"{calls} calls counted")
    return 0


if __name__ == "__main__":
    sys.exit(main())
