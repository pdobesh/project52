"""Write the six cut-offs, `policy/cutoffs-v1.json`, from the scores of the golden tasks.

python tools/pick_cutoffs.py --taskset-dir DIR --predictions FILE --golden-ids FILE --plan FILE
    [--out policy/cutoffs-v1.json] [--check]

The tool opens no label file and has no option for one. `--check` recomputes the file and compares:
because the rule leaves no freedom, equality shows that the numbers follow from the tagged plan.
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from b18_certify.run import add_input_arguments, cutoffs_from_files, dump_json, write_text  # noqa: E402

N_CERTIFICATE = 800
FEWEST = 29  # automated tasks without an error that X = 0.10 needs at delta = 0.05


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    add_input_arguments(parser)
    parser.add_argument("--out", type=Path, default=Path("policy/cutoffs-v1.json"))
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    try:
        document = cutoffs_from_files(args)
        if args.check:
            same = json.loads(args.out.read_text(encoding="utf-8")) == document
            print("unchanged" if same else f"{args.out.name} does not follow from the plan and the scores")
            return 0 if same else 1
        if args.out.exists():
            raise ValueError(f"{args.out.name} exists: the cut-offs are set once (use --check)")
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    write_text(args.out, dump_json(document))
    for cutoff, passed in zip(document["cutoffs"], document["golden_passed"]):
        print(f"cut-off {cutoff:.6f}: {passed} of {document['n_golden']} golden tasks pass")
    if document["golden_passed"][0] * N_CERTIFICATE < FEWEST * document["n_golden"]:
        print(f"warning: the first cut-off will pass fewer than {FEWEST} tasks and cannot be accepted")
    return 0


if __name__ == "__main__":
    sys.exit(main())
