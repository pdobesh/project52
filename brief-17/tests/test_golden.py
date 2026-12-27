"""The golden list draw on synthetic IDs (plan step 12)."""
import hashlib

import numpy
import pytest

from b17_release import golden

IDS = [f"{i:016x}" for i in range(1000)]


def test_draw_follows_the_seed_rule():
    seed = int.from_bytes(hashlib.sha256(b"20270101/triage/triage-v1/golden/0").digest()[:8], "big")
    picks = numpy.random.Generator(numpy.random.PCG64(seed)).choice(1000, 200, replace=False)
    drawn = golden.draw(IDS)
    assert drawn == sorted(IDS[i] for i in picks)
    assert len(set(drawn)) == 200 and drawn == golden.draw(IDS[::-1])


@pytest.mark.parametrize("ids", [IDS[:999], IDS[:999] + IDS[:1]])
def test_draw_needs_1000_different_ids(ids):
    with pytest.raises(ValueError):
        golden.draw(ids)
