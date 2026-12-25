"""One dev question per family through the local backend: no committed reference is blocked."""
import sys

import pytest

pytest.importorskip("statsmodels")
pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="the local backend needs Linux")

from b20_traps import family  # noqa: E402

from verify_harness import run_case  # noqa: E402


@pytest.mark.parametrize("name", family.FAMILIES)
def test_reference_passes(name, tmp_path):
    result, first = run_case(name, "reference", tmp_path)
    assert first["exit_status"] == "ok", first["stdout"]
    assert not result.findings
