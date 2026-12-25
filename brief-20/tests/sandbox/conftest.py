import hashlib
import sys
from pathlib import Path

import pytest

BRIEF = Path(__file__).resolve().parents[2]
sys.path.append(str(BRIEF / "sandbox"))

CSV = "id,v,g\n1,1.500000,a\n2,2.500000,b\n3,,a\n4,4.000000,b\n"


def make_request(code, tables=None, seeds=(7,), **limits):
    import runner

    entries = []
    for name, text in (tables or {"t": CSV}).items():
        data = text.encode()
        entries.append({"name": name, "csv": text, "sha256": hashlib.sha256(data).hexdigest(),
                        "bytes": len(data), "rows": text.count("\n") - 1})
    return {"exec_id": "0123456789abcdef", "code": code, "tables": entries, "seeds": list(seeds),
            "limits": {**runner.DEFAULT_LIMITS, **limits}}


@pytest.fixture
def execute():
    import runner

    def go(code, tables=None, seeds=(7,), **limits):
        return runner.run(make_request(code, tables, seeds, **limits), profile="ci")

    return go


@pytest.fixture
def request_of():
    return make_request
