"""`python -m b19_score.build_all`: model, reference summary and calibration on control_a, into plan/.

An existing model or summary is never overwritten: a rebuild with other bytes is an error.
"""

import json

from b19_monitor import canonical, reference as reference_module, scorer

from . import build_reference, calibrate, train_standin


def _write_once(path, data):
    if path.exists():
        if path.read_bytes() != data:
            raise SystemExit(f"{path.name} exists with other bytes; nothing was overwritten")
    else:
        path.write_bytes(data)


def main():
    manifest = json.loads((calibrate.STREAM_V1 / "manifest.json").read_bytes())
    calibrate.PLAN_DIR.mkdir(exist_ok=True)
    tasks, labels = calibrate.load("reference", 0)
    model = train_standin.train(tasks, labels, taskset_sha256=manifest["taskset_sha256"])
    model_path = calibrate.PLAN_DIR / "standin-model-v1.json"
    _write_once(model_path, train_standin.model_bytes(model))
    model = scorer.load_model(model_path)
    summary = build_reference.build(tasks, labels, model)
    summary_path = calibrate.PLAN_DIR / "reference-summary-v1.json"
    _write_once(summary_path, canonical.dumps_line(summary))
    summary = reference_module.load_reference(summary_path)
    print(f"model sha256 {model['sha256']}")
    print(f"reference sha256 {summary['sha256']}")
    print(f"reference errors {summary['errors']} of {summary['n_labelled']} (planned band 0.17 to 0.23)")
    thresholds, report = calibrate.run(model, summary)
    print(f"thresholds sha256 {canonical.sha256_hex(canonical.dumps_line(thresholds))}")
    for name, row in report.items():
        print(f"{name}: {row['alarms']} of {thresholds['n_batches']} alarm batches on control_a, "
              f"{row['streams_with_alarm']} of {thresholds['n_streams']} streams, {row['selection']}")


if __name__ == "__main__":
    main()
