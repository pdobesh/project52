"""The three figures of TALK.md, drawn from committed code and data. Plain SVG, no plotting library.

    python -m analysis.figures            (in brief-16/; writes figures/*.svg)
    python -m analysis.figures --check    (fails when a committed figure differs)
"""

import argparse
import json
import math
import sys
from pathlib import Path

from analysis.planned import read_rows
from evals.grading import load_tasks
from evalstats import detectable_difference
from evalstats.stopping import E_STOP, FUTILITY_STOP, LOOK_EVERY, e_value, futility
from plan.planfile import ROOT, load_plan, planned_order

OUT = ROOT / "figures"
INK, MUTED, GRID = "#191919", "#666666", "#e4e4e4"
BLUE, ORANGE, AQUA, YELLOW = "#257de0", "#f47230", "#00b894", "#f2a600"
WIDTH, HEIGHT = 760, 440
LEFT, RIGHT, TOP, BOTTOM = 70, 560, 90, 370


def text(x, y, body, size=13, colour=INK, anchor="start", bold=False):
    weight = ' font-weight="600"' if bold else ""
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{colour}" '
            f'text-anchor="{anchor}"{weight}>{body}</text>')


def line(x1, y1, x2, y2, colour=GRID, dash=""):
    extra = f' stroke-dasharray="{dash}"' if dash else ""
    return f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{colour}"{extra}/>'


def frame(title, subtitle, x_title, y_title, x_ticks, y_ticks, series, limits=(), note=""):
    """`x_ticks` and `y_ticks` are (position, label); `series` are (name, colour, [(x, y, tooltip)]);
    `limits` are (name, colour, y), drawn dashed and named in the legend."""
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" width="{WIDTH}" '
        f'height="{HEIGHT}" font-family="system-ui, sans-serif">',
        f'<rect width="{WIDTH}" height="{HEIGHT}" fill="#ffffff"/>',
        text(LEFT, 26, title, 16, bold=True),
        text(LEFT, 46, subtitle, 12, MUTED),
        text(LEFT, 61, note, 12, MUTED),
        text(LEFT, 76, y_title, 12, MUTED),
        text((LEFT + RIGHT) / 2, BOTTOM + 40, x_title, 12, MUTED, "middle"),
    ]
    for y, label in y_ticks:
        out += [line(LEFT, y, RIGHT, y), text(LEFT - 8, y + 4, label, 12, MUTED, "end")]
    for x, label in x_ticks:
        out.append(text(x, BOTTOM + 18, label, 12, MUTED, "middle"))
    out.append(line(LEFT, BOTTOM, RIGHT, BOTTOM, MUTED))
    out += [line(LEFT, y, RIGHT, y, colour, "5 4") for _, colour, y in limits]
    for index, (name, colour, points) in enumerate(series):
        path = " ".join(f"{x:.1f},{y:.1f}" for x, y, _ in points)
        out.append(f'<polyline points="{path}" fill="none" stroke="{colour}" stroke-width="2"/>')
        for x, y, tip in points:
            out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="{colour}" stroke="#ffffff" '
                       f'stroke-width="2"><title>{tip}</title></circle>')
        top = TOP + 6 + 22 * index
        out += [line(RIGHT + 24, top, RIGHT + 44, top, colour),
                f'<circle cx="{RIGHT + 34}" cy="{top}" r="4" fill="{colour}"/>',
                text(RIGHT + 52, top + 4, name, 12)]
    for index, (name, colour, _) in enumerate(limits, start=len(series)):
        top = TOP + 6 + 22 * index
        out += [line(RIGHT + 24, top, RIGHT + 44, top, colour, "5 4"), text(RIGHT + 52, top + 4, name, 12, MUTED)]
    out.append("</svg>")
    return "\n".join(out) + "\n"


def scale(low, high, start, end):
    return lambda value: start + (value - low) / (high - low) * (end - start)


def figure_detectable():
    tasks = [30, 60, 100, 200, 300]
    x = scale(0, 300, LEFT, RIGHT - 10)
    y = scale(0, 35, BOTTOM, TOP)
    series = []
    for share, colour in ((0.2, BLUE), (0.3, ORANGE), (0.4, AQUA)):
        points = []
        for n in tasks:
            found = detectable_difference(n, share)
            if found is not None:  # no point where even the whole share has too little power
                points.append((x(n), y(found), f"{n} tasks, disagreement {share}: {found} points"))
        series.append((f"disagreement {share}", colour, points))
    return frame(
        "Smallest difference that can be detected",
        "Exact McNemar test, two-sided 0.05, power 0.80, one trial per task. Calculation, no data.",
        "tasks", "points of pass rate",
        [(x(n), str(n)) for n in tasks], [(y(v), str(v)) for v in range(0, 36, 5)], series)


def figure_coverage():
    methods = (("clopper_pearson", "Clopper-Pearson", BLUE), ("t_interval", "t interval", ORANGE),
               ("beta_binomial", "beta-binomial", AQUA), ("wilson_pooled", "Wilson, pooled (wrong)", YELLOW))
    rates = [30, 60, 85, 90, 95]
    rows = {}
    with open(ROOT / "sim" / "results" / "full-grid.ndjson", encoding="utf-8") as handle:
        for raw in handle:
            row = json.loads(raw)
            rows[row["cell_id"], row["method"]] = row
    x = scale(0, len(rates) - 1, LEFT + 20, RIGHT - 20)
    y = scale(0.80, 1.00, BOTTOM, TOP)
    series = []
    for method, name, colour in methods:
        points = []
        for place, rate in enumerate(rates):
            row = rows[f"latent_normal-n30-m3-p{rate}-d0-rt50-ri0", method]
            share = row["covered_k"] / row["runs"]
            points.append((x(place), y(share),
                           f"{name}, rate 0.{rate}: covered {row['covered_k']:,} of {row['runs']:,} runs"))
        series.append((name, colour, points))
    limits = [("claimed: 0.95", MUTED, y(0.95)), ("rule: 0.93", INK, y(0.93))]
    return frame(
        "Coverage of a 95% interval in simulation",
        "Source: sim. 30 tasks, 3 trials, rho_T 0.5, rho_I 0; 10,000 runs per point. Axis starts at 0.80.",
        "true pass rate (not to scale)", "share of runs that cover the truth",
        [(x(i), f"0.{r}") for i, r in enumerate(rates)],
        [(y(v / 100), f"{v / 100:.2f}") for v in range(80, 101, 5)], series, limits,
        "Claimed ranges: t interval below 0.85 (at 0.85 from 60 tasks), beta-binomial from 0.90.")


def figure_evalue():
    plan = load_plan()
    order = planned_order(plan, load_tasks(ROOT / plan["taskset"]["path"], "test"))
    answers = {}
    for row in read_rows(ROOT / "results" / "b16-ab.ndjson"):
        if row["trial_no"] == 1:
            answers.setdefault(row["task_id"], {})[row["arm"]] = row["is_correct"]
    b = c = 0
    looks = []
    for number, task in enumerate(order, start=1):
        pair = answers.get(task)
        if pair is None or len(pair) < 2:
            break
        b += pair["B"] and not pair["A"]
        c += pair["A"] and not pair["B"]
        if number % LOOK_EVERY == 0:
            looks.append((number, b, c))
    x = scale(0, 200, LEFT, RIGHT - 10)
    log_y = scale(math.log10(0.01), math.log10(100), BOTTOM, TOP)

    def y(value):
        return log_y(math.log10(value))

    series = [
        ("E for B better", BLUE,
         [(x(n), y(e_value(b, c)), f"{n} tasks, b {b}, c {c}: E {e_value(b, c):.3f}") for n, b, c in looks]),
        ("ratio for no difference", ORANGE,
         [(x(n), y(futility(b, c)), f"{n} tasks: ratio {futility(b, c):.3f}") for n, b, c in looks]),
    ]
    limits = [(f"stop for B at E of {E_STOP}", BLUE, y(E_STOP)),
              (f"stop at ratio {FUTILITY_STOP}", ORANGE, y(FUTILITY_STOP))]
    last = looks[-1]
    return frame(
        "The primary comparison stopped at no difference",
        f"Source: measured. Prompt B against A, Nova Lite. {last[0]} of 200 tasks, b {last[1]}, c {last[2]}.",
        "tasks in the planned order", "evidence (log scale)",
        [(x(n), str(n)) for n in range(0, 201, 40)],
        [(y(v), f"{v:g}") for v in (0.01, 0.1, 1, 10, 100)], series, limits)


FIGURES = {"detectable.svg": figure_detectable, "coverage.svg": figure_coverage, "evalue.svg": figure_evalue}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Draw the figures of TALK.md.")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args(argv)
    stale = []
    for name, draw in FIGURES.items():
        body = draw().encode()
        path = args.out / name
        if args.check:
            if not path.exists() or path.read_bytes() != body:
                stale.append(name)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(body)
    if stale:
        print("stale: " + ", ".join(stale), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
