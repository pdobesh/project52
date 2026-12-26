"""Offline rehearsal of runbook steps 11 to 14: the drill tool, the real handler, the pull, the tables, teardown.

Fake S3, SSM, CloudWatch and clock; nothing reaches AWS or GitHub, and every file goes into a temp folder.
The drill streams are replayed in verify mode, so the test is skipped where the plan tag is not available.
The replay of nine streams and the monitor runs take a few minutes: set B19_REHEARSAL=1 to run it.
"""

import datetime
import hashlib
import importlib.util
import io
import json
import os
import shutil
import sys
from pathlib import Path

import pytest

from b19_monitor import handler
from b19_score import claims_check, live_table, planfile, readme_blocks

ROOT = Path(__file__).resolve().parents[1]
BRIEF16 = ROOT.parent / "brief-16"
T0 = datetime.datetime(2027, 3, 1, 10, 0, tzinfo=datetime.timezone.utc)
SCHEDULE_S = 900

if os.environ.get("B19_REHEARSAL") != "1":
    pytest.skip("set B19_REHEARSAL=1 to run the rehearsal", allow_module_level=True)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


drill = load("b19_drill_rehearsal", ROOT / "tools" / "drill.py")


class S3Error(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


class World:
    """One bucket, one switch, the metrics and the clock; the monitor runs every 15 minutes of the clock."""

    def __init__(self):
        self.moment = T0
        self.objects = {}  # key -> (bytes, last modified)
        self.switch = "true"
        self.metrics, self.statuses = [], []
        self.next_run = T0 + datetime.timedelta(seconds=SCHEDULE_S - 1)

    # clock

    def now(self):
        return self.moment

    def sleep(self, seconds):
        end = self.moment + datetime.timedelta(seconds=seconds)
        while self.next_run <= end:
            self.moment = self.next_run
            self.statuses.append(self.monitor().invoke(lambda: 300_000))
            self.next_run += datetime.timedelta(seconds=SCHEDULE_S)
        self.moment = end

    def monitor(self):
        plan_sha = hashlib.sha256((ROOT / planfile.PLAN_REL).read_bytes()).hexdigest()
        return handler.Monitor(self, self, self, "bucket", "drill/", "e" * 64, plan_sha, now=self.now)

    # S3, as a role whose ListBucket is limited to prefixes sees it

    @staticmethod
    def etag(body):
        return hashlib.md5(body).hexdigest()

    def put_object(self, Bucket, Key, Body, IfNoneMatch=None, IfMatch=None):
        if IfNoneMatch and Key in self.objects:
            raise S3Error("PreconditionFailed")
        if IfMatch and (Key not in self.objects or self.etag(self.objects[Key][0]) != IfMatch):
            raise S3Error("PreconditionFailed")
        self.objects[Key] = (bytes(Body), self.moment)
        return {"ETag": self.etag(Body)}

    def get_object(self, Bucket, Key):
        if Key not in self.objects:
            raise S3Error("AccessDenied")
        body, modified = self.objects[Key]
        return {"Body": io.BytesIO(body), "ETag": self.etag(body), "LastModified": modified}

    def list_objects_v2(self, Bucket, Prefix, Delimiter=None, MaxKeys=1000, ContinuationToken=None):
        keys = sorted(k for k in self.objects if k.startswith(Prefix))
        if Delimiter:
            found = sorted({Prefix + k[len(Prefix):].split(Delimiter)[0] + Delimiter for k in keys})
            return {"CommonPrefixes": [{"Prefix": p} for p in found], "IsTruncated": False}
        return {"Contents": [{"Key": k} for k in keys[:MaxKeys]]} if keys else {}

    # SSM and CloudWatch

    def get_parameter(self, Name):
        return {"Parameter": {"Value": self.switch}}

    def put_metric_data(self, Namespace, MetricData):
        self.metrics.append((self.moment, {m["MetricName"]: m["Value"] for m in MetricData}))


@pytest.fixture(scope="module")
def rehearsal(tmp_path_factory):
    """The round of eight, then the ninth run with the switch off, in the order of the workflow."""
    try:
        for split in ("control_b", "drift"):
            planfile.require_tag(split, verify=True)
    except planfile.PlanError as error:
        pytest.skip(f"no replay without the plan tag: {error}")
    work = tmp_path_factory.mktemp("rehearsal")
    world = World()
    drills = []
    for mode in ("eight", "switch-off"):
        world.sleep(3 * SCHEDULE_S)
        world.switch = "true" if mode == "eight" else "false"
        run_id = drill.new_id("b19", world.now())
        for position in drill.positions_for(mode, "1"):
            folder = work / f"prepared-{mode}-{position}"
            drill.prepare(mode, str(position), folder)
            meta, batches, labels = drill.read_prepared(folder)
            row, detail = drill.run_drill(world, "bucket", meta, batches, labels, run_id, "0" * 40,
                                          now=world.now, sleep=world.sleep)
            drills.append((row, detail))
            shutil.rmtree(folder)
            world.sleep(1200)
    return world, drills, work


def test_every_drill_is_correct(rehearsal):
    world, drills, _ = rehearsal
    assert [(r["arm"], r["outcome"], d["mismatch"]) for r, d in drills] == (
        [("live-equals-offline", "correct", [])] * 8 + [("switch-off", "correct", [])])
    assert [d["position"] for _, d in drills] == list(range(1, 10))
    # Reported apart and never decisive (the plan promises batch and channel): only rounding noise is expected,
    # because the monitor reads the rows from JSON and may add them up in another order.
    assert max(d["max_stat_diff"] for _, d in drills[:8]) < 1e-9  # the ninth has no result to compare
    # The ninth run is past the index age when the runbook lets the switch go back to true.
    world.sleep(3 * 3600)  # still off: runbook step 11 waits before the switch goes back
    world.switch = "true"
    world.sleep(2 * SCHEDULE_S)
    ninth = drills[-1][1]["drill_run_id"]
    assert f"monitor/{ninth}/result.json" not in world.objects


def test_pull_tables_claims_and_teardown(rehearsal, monkeypatch):
    world, drills, work = rehearsal
    monkeypatch.syspath_prepend(str(BRIEF16))
    pull_results = load("b16_pull_rehearsal", BRIEF16 / "tools" / "pull_results.py")

    class Store:
        account = "1" * 4 + "2" * 4 + "3" * 4

        def read_all(self, prefix):
            return {k: body for k, (body, _) in world.objects.items() if k.startswith(prefix)}

    repo = work / "repo"
    copy = repo / "brief-19"
    # Never the generated rows (fixtures/**/data, over 1 GB) or the Terraform providers: they fill a disk.
    shutil.copytree(ROOT, copy, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", ".terraform",
                                                              "data", "build"))
    for stale in (copy / live_table.RESULTS, copy / live_table.DETAILS, copy / "results" / "b19-live.source.json"):
        stale.unlink(missing_ok=True)
    prefixes = [f"drill/{d['drill_run_id']}/result/" for _, d in drills]
    pull_results.pull(prefixes, Store(), root=repo)

    text = live_table.report(copy)
    assert "8 of 8 (different 0, no answer 0, missing 0)" in text and "no result object, as required" in text
    assert readme_blocks.main(["write"], root=copy) == 0
    assert readme_blocks.main(["check"], root=copy) == 0
    assert "8 of 8" in (copy / "README.md").read_text(encoding="utf-8")
    assert claims_check.faults(copy) == []

    if sys.platform == "win32" or not shutil.which("bash"):
        return
    teardown = load("b19_teardown_rehearsal", ROOT / "tests" / "test_teardown.py")
    state = teardown.healthy()
    keys = [p + "b19-live.ndjson" for p in prefixes]
    rows = (copy / live_table.RESULTS).read_text(encoding="utf-8")
    state["git_show"] = [0, rows]
    state["objects"] = {f"s3://{teardown.RUNS}/{k}": [0, world.objects[k][0].decode()] for k in keys}
    # Nine drills are more than 1,000 objects, so the CLI prints the query once per page.
    state["aws"]["s3api list-objects-v2"] = [0, "\t".join(keys[:8]) + "\n" + keys[8] + "\n"]
    tmp = work / "teardown"
    tmp.mkdir()
    done = teardown.Run(tmp, state, ["before"])
    assert done.code == 0 and "before: all checks passed." in done.out, done.out + done.err
