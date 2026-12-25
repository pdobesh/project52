"""The committed scripts of the families on the ``local`` backend, screened as for the dev set.

Linux only: the runner needs ``resource``.
"""

import sys

import pytest

from b20_grade.backend import LocalRunner
from b20_grade.screen import FAMILIES, load_source, screen_family, SOURCE

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the runner is Linux")


@pytest.mark.parametrize("family", [f for f in FAMILIES if f not in
                                    ("multiple_testing", "optional_stopping",
                                     "pseudo_replication")])
def test_family_fills_its_dev_places(family):
    source = load_source(SOURCE)
    _, row = screen_family(source, family, "dev", LocalRunner(), cap=10)
    assert row["kept"] == row["wanted"], row
