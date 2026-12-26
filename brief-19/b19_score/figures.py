"""The three figures of TALK.md as SVG, built from the three committed result files.

    python -m b19_score.figures      writes results/figures/*.svg

The counts, bounds and checks are those of ``b19_score.aggregate``; nothing is scored or replayed.
The bytes depend only on the result files and the plan. Without a complete set of result files the
command refuses and writes nothing.
"""

import json
from pathlib import Path
from xml.sax.saxutils import escape

from b19_score import aggregate, planfile, score

ROOT = Path(__file__).resolve().parents[1]
FIGURE_DIR = "results/figures"
FILES = ("fig1-detection.svg", "fig2-false-alarms.svg", "fig3-concept-swap.svg")
TIMELINE_TYPE = "concept_swap"

SURFACE, INK, SECOND, MUTED, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#898781", "#e1e0d9"
BLUE, PALE = "#2a78d6", "#cde2fb"


class FigureError(RuntimeError):
    pass


def _n(value):
    """A coordinate with a fixed number of places, so that the bytes are stable."""
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _text(x, y, value, size=13, fill=INK, anchor="start", weight="normal"):
    return (f'<text x="{_n(x)}" y="{_n(y)}" font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(value)}</text>')


def _rect(x, y, width, height, fill, stroke="none"):
    return (f'<rect x="{_n(x)}" y="{_n(y)}" width="{_n(width)}" height="{_n(height)}" rx="3" '
            f'fill="{fill}" stroke="{stroke}"/>')


def _line(x1, y1, x2, y2, stroke=GRID, width=1, dash=None):
    dashed = f' stroke-dasharray="{dash}"' if dash else ""
    return (f'<line x1="{_n(x1)}" y1="{_n(y1)}" x2="{_n(x2)}" y2="{_n(y2)}" stroke="{stroke}" '
            f'stroke-width="{_n(width)}"{dashed}/>')


def _svg(width, height, title, body, notes, out):
    """A whole document: title, body, notes and the source of the figures."""
    lines = [*notes,
             f"Source: {out['source']}; detectors on simulated streams, synthetic data. Unit: the {out['unit']}.",
             f"Run {out['run_id']}; plan {out['plan_sha256']}."]
    total = height + 18 * len(lines) + 12
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{total}" '
             f'viewBox="0 0 {width} {total}" font-family="system-ui, sans-serif" role="img">',
             f"<title>{escape(title)}</title>",
             _rect(0, 0, width, total, SURFACE),
             _text(16, 28, title, size=17, weight="600"),
             *body,
             *(_text(16, height + 18 * i + 12, line, size=12, fill=SECOND) for i, line in enumerate(lines)),
             "</svg>"]
    return ("\n".join(parts) + "\n").encode("utf-8")


def detection_figure(out):
    """Figure 1: detected within the horizon, drift type by arm; darker is more streams."""
    left, top, width, height = 160, 92, 148, 52
    rows = {(r["drift_type"], r["arm"]): r for r in out["detection"]}
    body = []
    for column, arm in enumerate(score.ARMS):
        x = left + column * width + width / 2
        body.append(_text(x, 62, arm, anchor="middle", weight="600"))
        role = "monitor" if arm in planfile.MONITORS else "baseline"
        body.append(_text(x, 80, role, size=12, fill=SECOND, anchor="middle"))
    for line, drift_type in enumerate(planfile.DRIFT_TYPES):
        y = top + line * height
        body.append(_text(16, y + 24, drift_type))
        body.append(_text(16, y + 41, f"H = {score.horizon(drift_type)} batches", size=11, fill=SECOND))
        for column, arm in enumerate(score.ARMS):
            row = rows[drift_type, arm]
            x = left + column * width
            share = row["detected"] / row["of"]
            # One hue from the surface to the full blue.
            fill = "#" + "".join(
                f"{round(int(SURFACE[i:i + 2], 16) * (1 - share) + int('1c5cab'[i - 1:i + 1], 16) * share):02x}"
                for i in (1, 3, 5))
            ink = "#ffffff" if share > 0.55 else INK
            body.append(_rect(x + 1, y + 1, width - 2, height - 2, fill, stroke=GRID))
            mark = " *" if row["expectation"] == "expected" else ""
            body.append(_text(x + width / 2, y + 23, f"{row['detected']} of {row['of']}{mark}",
                              size=14, fill=ink, anchor="middle", weight="600"))
            body.append(_text(x + width / 2, y + 41, f"lower {row['lower_bound']:.3f}",
                              size=12, fill=ink, anchor="middle"))
    notes = ["Streams with a valid alarm within the horizon H, with the exact one-sided 95% lower bound.",
             "* expected by the plan. Each bound holds for one cell; no correction for the number of cells."]
    return _svg(left + len(score.ARMS) * width + 16, top + len(planfile.DRIFT_TYPES) * height + 14,
                "Detected within the horizon, drift type by monitor", body, notes, out)


def false_alarm_figure(out, budget):
    """Figure 2: alarm batches and alarm streams on control_b, with the budget of the monitors."""
    left, plot, step, panel = 160, 420, 34, 34 + 34 * len(score.ARMS) + 34
    body = []
    specs = (("Alarm batches", "alarm_batches", "of_batches", "batch_upper_bound",
              budget["max_alarm_batches"], 4),
             ("Streams with an alarm", "alarm_streams", "of_streams", "stream_upper_bound",
              budget["max_alarm_streams"], 3))
    for number, (label, count, of, bound, limit, places) in enumerate(specs):
        top = 52 + number * panel
        rows = out["control"]
        scale = plot / (1.05 * max([limit] + [r[bound] * r[of] for r in rows]))
        body.append(_text(16, top + 12, f"{label} on control_b, of {rows[0][of]:,}", weight="600"))
        monitor_lines = []
        for line, row in enumerate(rows):
            y = top + 28 + line * step
            monitor = not row["baseline"]
            if monitor:
                monitor_lines.append(y)
            upper = left + row[bound] * row[of] * scale
            body.append(_text(16, y + 15, row["arm"] + ("" if monitor else " (baseline)")))
            body.append(_rect(left, y + 2, row[count] * scale, 18, BLUE if monitor else MUTED))
            body.append(_line(left + row[count] * scale, y + 11, upper, y + 11, stroke=SECOND, width=1.5))
            body.append(_line(upper, y + 5, upper, y + 17, stroke=SECOND, width=1.5))
            verdict = "" if not monitor else "; within" if row[count] <= limit else "; OVER"
            body.append(_text(left + plot + 16, y + 15,
                              f"{row[count]:,} of {row[of]:,} (upper {row[bound]:.{places}f}){verdict}", size=12))
        bottom = top + 28 + len(rows) * step
        body.append(_line(left, top + 24, left, bottom, stroke=MUTED))
        # The line spans the monitors only: baselines have no budget.
        x = left + limit * scale
        body.append(_line(x, min(monitor_lines) - 4, x, max(monitor_lines) + 26, stroke=INK, width=2, dash="5 3"))
        body.append(_text(x + 4, bottom + 12, f"budget {limit}", size=12))
        body.append(_line(x, max(monitor_lines) + 26, x, bottom + 4, stroke=GRID, dash="2 3"))
    met = "met" if out["budget"]["met"] else "not met"
    notes = [f"Budget of each monitor, both limits: {met} for all three together. Baselines are only reported.",
             "Whisker: exact one-sided 95% upper bound. The batch bound assumes independent batches."]
    return _svg(left + plot + 270, 52 + 2 * panel, "False alarms on control_b against the budget",
                body, notes, out)


def timeline_stream(details):
    """The records of the first concept_swap stream by ID, keyed by arm."""
    found = [d for d in details if d["drift_type"] == TIMELINE_TYPE]
    first = min(d["task_id"] for d in found)
    return first, {d["arm"]: d for d in found if d["task_id"] == first}


def timeline_figure(out, details, label_delay):
    """Figure 3: alarms of the three monitors on one stream, with onset and label delay."""
    task_id, records = timeline_stream(details)
    onset, limit = records["accuracy"]["onset_batch"], records["accuracy"]["horizon"]
    n_batches = records["accuracy"]["n_batches"]
    left, step, top, row_height = 160, 12, 84, 46
    bottom = top + row_height * len(planfile.MONITORS)
    x = lambda batch: left + batch * step
    body = [_text(x(onset) - 4, 58, f"onset, batch {onset}", size=12, anchor="end"),
            _text(x(onset + limit) + 4, 58, f"end of horizon, H = {limit}", size=12),
            _rect(x(onset), top, limit * step, bottom - top, "#f0efec")]
    for line, arm in enumerate(planfile.MONITORS):
        record = records[arm]
        lag = score.ACCURACY_LAG if arm == "accuracy" else 0
        y = top + line * row_height + row_height / 2
        body.append(_text(16, y, arm, weight="600"))
        kind = "labels" if lag else "inputs"
        body.append(_text(16, y + 16, f"reads {kind}", size=11, fill=SECOND))
        body.append(_line(left, y, x(n_batches), y))
        if lag:
            body.append(_rect(x(onset), y - 8, label_delay * step, 16, PALE))
            body.append(_text(x(onset + limit) + 4, y - 10, f"label delay: {label_delay} batches",
                              size=11, fill=SECOND))
        for alarm in record["alarms"]:
            centre = x(alarm["batch"]) + step / 2
            # Filled: the alarm draws on a batch at or after the onset. Hollow: false.
            fill = SURFACE if alarm["batch"] - lag < onset else BLUE
            body.append(f'<circle cx="{_n(centre)}" cy="{_n(y)}" r="5" fill="{fill}" '
                        f'stroke="{BLUE}" stroke-width="2"/>')
        verdict = (f"detected, delay {record['delay_batches']}" if record["detected"]
                   else f"not detected within {limit}")
        body.append(_text(x(n_batches) + 14, y + 4, verdict, size=12))
    body.append(_line(x(onset), 64, x(onset), bottom, stroke=INK, width=2))
    body.append(_line(x(onset + limit), 64, x(onset + limit), bottom, stroke=MUTED, dash="4 3"))
    for batch in [*range(0, n_batches, 10), n_batches - 1]:
        body.append(_text(x(batch) + step / 2, bottom + 16, str(batch), size=11, fill=SECOND, anchor="middle"))
    body.append(_text(x(n_batches / 2), bottom + 34, "batch", size=12, fill=SECOND, anchor="middle"))
    notes = [f"Stream {task_id}: the first {TIMELINE_TYPE} stream by ID, not chosen by its result.",
             "Filled mark: alarm on data from the onset on. Hollow mark: false alarm, before the onset."]
    return _svg(x(n_batches) + 170, bottom + 46, f"One {TIMELINE_TYPE} stream: alarms of the monitors",
                body, notes, out)


def _read(path):
    return [json.loads(line) for line in path.read_bytes().splitlines()]


def build(root=ROOT):
    """File name -> SVG bytes; writes nothing."""
    root = Path(root)
    missing = [name for name in aggregate.RESULTS if not (root / name).is_file()]
    if missing:
        raise FigureError(f"results do not exist yet, missing: {', '.join(missing)}; no figure was written")
    try:
        control, drift, details = (_read(root / name) for name in aggregate.RESULTS)
        plan = planfile.load_plan(root / planfile.PLAN_REL)
        out = aggregate.build(control, drift, details, plan)
        figures = (detection_figure(out), false_alarm_figure(out, plan["budget"]),
                   timeline_figure(out, details, plan["label_delay_batches"]))
    except (OSError, ValueError, KeyError, planfile.PlanError) as error:
        raise FigureError(f"the result files do not give the figures: {error}") from error
    return dict(zip(FILES, figures))


def write(root=ROOT):
    """Writes the three figures under results/figures and returns their paths."""
    figures = build(root)
    folder = Path(root) / FIGURE_DIR
    folder.mkdir(parents=True, exist_ok=True)
    for name, data in figures.items():
        (folder / name).write_bytes(data)
    return [folder / name for name in figures]


def main():
    try:
        written = write()
    except FigureError as error:
        raise SystemExit(str(error)) from error
    for path in written:
        print(path.relative_to(ROOT).as_posix())


if __name__ == "__main__":
    main()
