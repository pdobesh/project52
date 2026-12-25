"""`python -m b19_score.drill_log`: writes fixtures/drill-log/offline-alerts-v1.ndjson.

The log is what `tools/drill.py` compares each drill with (and `drift-drills.yml` refuses to write
anything when the replay differs): one line per alarm of the eight selected streams, with `stream_id`,
`monitor`, `batch` and `channel`.

Who and when: step 12.6, once, in WSL from a clean checkout, after the tag `plan-b19-v1` and the
committed model, reference summary and thresholds; the session of this brief runs it and commits the
file after the security gate. The selection holds control_b and drift streams, so the command refuses
without the tag. An existing log is never overwritten with other bytes.
"""

import importlib.util
from pathlib import Path

from b19_monitor import canonical, monitor, reference as reference_module, scorer

from . import offline, planfile

BRIEF = Path(__file__).resolve().parents[1]
LOG = BRIEF / "fixtures" / "drill-log" / "offline-alerts-v1.ndjson"
FIELDS = ("stream_id", "monitor", "batch", "channel")


def log_bytes(alarms_by_stream):
    """Canonical lines from {stream_id: alarm rows}, sorted by stream, batch and monitor."""
    rows = [{"stream_id": stream_id, **{name: alarm[name] for name in FIELDS[1:]}}
            for stream_id, alarms in alarms_by_stream.items() for alarm in alarms]
    rows.sort(key=lambda r: (r["stream_id"], r["batch"], r["monitor"]))
    return b"".join(canonical.dumps_line(row) for row in rows)


def _drill_tool():
    spec = importlib.util.spec_from_file_location("b19_drill_tool", BRIEF / "tools" / "drill.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    # verify=True: the log may be built after step 13 has written the result files.
    for split in ("control_b", "drift"):
        planfile.require_tag(split, verify=True)
    from b19_stream import layout

    drill = _drill_tool()
    plan = BRIEF / "plan"
    reference = reference_module.load_reference(plan / "reference-summary-v1.json")
    thresholds = monitor.load_thresholds(plan / "thresholds-v1.json")
    # A model is used only when its digest equals the one recorded with the thresholds.
    model = scorer.load_model(plan / "standin-model-v1.json", thresholds["model_sha256"])
    manifest = (BRIEF / "fixtures" / "labsim" / "v1" / drill.TASKSET_ID / "manifest.json").read_text(
        encoding="utf-8")

    found = {}
    for position in drill.select_streams(layout)[:8]:
        pairs, _, _ = drill.rebuild(position["s"], model)
        drill.check_manifest(pairs, manifest)
        alarms, _ = offline.run_stream(iter(pairs), model, reference, thresholds, drill.TASKSET_ID)
        found[position["stream_id"]] = alarms
    data = log_bytes(found)
    if LOG.exists() and LOG.read_bytes() != data:
        raise SystemExit(f"{LOG.name} exists with other bytes; nothing was overwritten")
    LOG.parent.mkdir(parents=True, exist_ok=True)
    LOG.write_bytes(data)
    print(f"{data.count(10)} alarm lines from {len(found)} streams, sha256 {canonical.sha256_hex(data)}")


if __name__ == "__main__":
    main()
