"""A fake drill, through the release log and the result files, into the README tables."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parent / "tools"), str(HERE.parent / "plan")]

import build_readme  # noqa: E402
import planfile  # noqa: E402
import test_drill  # noqa: E402
import write_drill_results as writer  # noqa: E402
from b17_release import drill, release, verify  # noqa: E402

RUN = test_drill.fake.RUN


def download(deps, folder):
    for (_, key), data in deps.store.objects.items():
        if key.startswith(f"release-log/{RUN}/"):
            (folder / key.rsplit("/", 1)[1]).write_bytes(data)


def fake_drill(tmp_path):
    deps, released, context = test_drill.world()
    context["plan_sha256"] = planfile.plan_sha256(planfile.load_plan())
    release.log_json(deps, RUN, "drill.json", {"run_id": RUN, "drill_set": RUN, "resume_from": 0})
    build = {"canonical_sha256": "a" * 64, "artefact_sha256": "b" * 64, "cpu": "x"}
    release.log_json(deps, RUN, "rebuild.json", {"summary": verify.rebuild_summary([build] * 5)})
    runs = drill.schedule(RUN, test_drill.RELEASED, test_drill.SILENT, test_drill.GOOD,
                          test_drill.reverse)
    drill.run_drill(lambda: deps, RUN, released, runs, context, log=lambda _: None)
    folder = tmp_path / RUN
    folder.mkdir()
    download(deps, folder)
    return folder


def test_drill_reaches_the_readme(tmp_path):
    folder, results = fake_drill(tmp_path), tmp_path / "results"
    assert writer.main([str(folder)], results) == 0
    lines = (results / "b17-drill.ndjson").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 16 and all(json.loads(line)["is_correct"] for line in lines)
    detail = json.loads((results / "detail" / "b17-drill.json").read_text(encoding="utf-8"))
    bad = {}
    for run in detail["runs"]:
        bad[run["fault"]] = bad.get(run["fault"], 0) + run["bad_version_requests"]
    # Stopped at the gate: no replayed request. An alarm: the answers that were really counted.
    assert bad["silently_worse"] == 0 == bad["good"] and bad["slow"] > 0

    text = (HERE.parent / "README.md").read_text(encoding="utf-8")
    built = build_readme.build(text, results, planfile.load_plan())
    rows = {row.split("|")[1]: row.split("|")[2:-1] for row in built.splitlines()
            if row.startswith("|")}
    for fault, gate, alarm in (("silently worse", "4", "0"), ("slow", "0", "4"),
                               ("fails on unknown service", "0", "4")):
        assert rows[fault][:4] == ["4", gate, alarm, "0"]
        assert rows[fault][-1] == str(bad[fault.replace(" ", "_")])
    assert "Good releases wrongly stopped: 0 of 4." in built and "Rebuilds equal: 5 of 5." in built


def test_an_unfinished_drill_writes_nothing(tmp_path):
    folder, results = fake_drill(tmp_path), tmp_path / "results"
    next(folder.glob("dr-*.ndjson")).unlink()
    assert writer.main([str(folder)], results) == 1
    assert not results.exists()


def test_a_stopped_drill_stays_in_the_readme(tmp_path):
    folder, results = fake_drill(tmp_path), tmp_path / "results"
    next(folder.glob("dr-*.ndjson")).unlink()
    assert writer.main(["--stopped", str(folder)], results) == 0
    assert f"Stopped drill `{RUN}`, not in the table: 15 of 16 runs have a result, 0 of them wrong." in build_readme.release_table(results)
