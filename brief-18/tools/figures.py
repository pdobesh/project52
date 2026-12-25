"""Draw the three figures of TALK.md as SVG from committed result files. Standard library only.

python tools/figures.py            write figures/*.svg for every result file that exists
python tools/figures.py --check    compare only; exit code 1 on a difference

A result file that does not exist gives "not run" and no figure. The drill file holds the position
of the swap and of the alarm, not the path of the CUSUM, so figure 3 shows positions only.
"""

import argparse
import json
import sys
from html import escape
from pathlib import Path

BRIEF = Path(__file__).resolve().parents[1]
X = 0.10  # plan/analysis-plan-v1.yaml; the report does not carry it, a test compares the two

# Okabe-Ito colours. Every series also differs in shape, fill or text, not in colour alone.
BLUE, ORANGE, RED, GREY, BLACK = "#0072B2", "#E69F00", "#D55E00", "#767676", "#000000"
WIDTH = 960


def num(value) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


def text(x, y, content, size=14, anchor="start", extra="") -> str:
    return (f'<text x="{num(x)}" y="{num(y)}" font-size="{size}" text-anchor="{anchor}"{extra}>'
            f"{escape(str(content))}</text>")


def line(x1, y1, x2, y2, colour=BLACK, width=1, dash="") -> str:
    dashed = f' stroke-dasharray="{dash}"' if dash else ""
    return (f'<line x1="{num(x1)}" y1="{num(y1)}" x2="{num(x2)}" y2="{num(y2)}" stroke="{colour}" '
            f'stroke-width="{num(width)}"{dashed}/>')


def rect(x, y, width, height, fill, stroke="none") -> str:
    return (f'<rect x="{num(x)}" y="{num(y)}" width="{num(width)}" height="{num(height)}" '
            f'fill="{fill}" stroke="{stroke}"/>')


def circle(x, y, radius, fill, stroke="none") -> str:
    return f'<circle cx="{num(x)}" cy="{num(y)}" r="{num(radius)}" fill="{fill}" stroke="{stroke}"/>'


def diamond(x, y, r, fill) -> str:
    points = f"{num(x)},{num(y - r)} {num(x + r)},{num(y)} {num(x)},{num(y + r)} {num(x - r)},{num(y)}"
    return f'<polygon points="{points}" fill="{fill}" stroke="{BLACK}"/>'


def document(title: str, height, body: list) -> str:
    head = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{num(height)}" '
            f'viewBox="0 0 {WIDTH} {num(height)}" font-family="sans-serif" fill="{BLACK}" role="img">')
    return "\n".join([head, f"<title>{escape(title)}</title>", rect(0, 0, WIDTH, height, "#FFFFFF"),
                      text(20, 30, title, 19), *body, "</svg>"]) + "\n"


def source_line(source: str) -> str:
    if source not in ("sim", "measured"):
        raise ValueError(f"unknown source: {source}")
    return f"Source: {source}. Synthetic data."


# --- 1: error rate against automated share -----------------------------------------------------

def risk_figure(report: dict) -> str:
    n, points, marks = report["n"], report["risk_coverage"], report["cutoffs"]
    top = max([X, *(p["risk"] for p in points)])
    step = 0.05 if top <= 0.4 else 0.2
    ticks = int(top / step) + 1
    y_max = ticks * step
    left, right, upper, lower = 80, 920, 100, 440

    def px(share):
        return left + share * (right - left)

    def py(rate):
        return lower - rate / y_max * (lower - upper)

    note = " A stand-in model, not a result of Brief 18." if report["source"] == "sim" else ""
    body = [text(20, 54, f"{source_line(report['source'])} {n} calibration tasks.{note}"),
            text(20, 74, f"Wrong means: {report['wrong_means']}.")]
    for i in range(ticks + 1):
        y = py(i * step)
        body += [line(left, y, right, y, "#DDDDDD"), text(left - 8, y + 5, f"{i * step:.2f}", anchor="end")]
    for i in range(6):
        x = px(i / 5)
        body += [line(x, lower, x, lower + 5), text(x, lower + 22, f"{i / 5:.1f}", anchor="middle")]
    body += [line(left, lower, right, lower), line(left, upper, left, lower),
             text((left + right) / 2, lower + 44, "Automated share (automated tasks / all tasks)",
                  anchor="middle"),
             text(24, (upper + lower) / 2, "Error rate among automated tasks (errors / automated)",
                  anchor="middle", extra=f' transform="rotate(-90 24 {num((upper + lower) / 2)})"'),
             line(left, py(X), right, py(X), RED, 2, "8 5"),
             text(left + 8, py(X) - 7, f"target X = {X:.2f}")]
    if points:
        path = " ".join(f"{num(px(p['coverage']))},{num(py(p['risk']))}" for p in points)
        body.append(f'<polyline points="{path}" fill="none" stroke="{BLUE}" stroke-width="2"/>')
    y = lower + 92
    body += [text(20, y - 20, "Cut-offs, strict to loose (orange diamonds); blue line: every distinct score.")]
    for index, mark in enumerate(marks, 1):
        m, k = mark["m"], mark["k"]
        counts = f"{index}: cut-off {mark['cutoff']:.6f}, automated {m} of {n}"
        if m:
            x, at = px(m / n), py(k / m)
            body += [diamond(x, at, 7, ORANGE), text(x, at - 12, index, anchor="middle")]
            counts += f", errors {k} of {m}"
        else:
            counts += ", not drawn"
        body.append(text(20 if index <= 3 else 490, y + (index - 1) % 3 * 20, counts))
    return document("Error rate against automated share", y + 60, body)


# --- 2: how often the target is broken ---------------------------------------------------------

def simulation_figure(data: dict) -> str:
    if data["source"] != "sim":
        raise ValueError("this figure takes simulated rows only")
    rows, delta = data["rows"], data["rows"][0]["delta"]
    if any(r["delta"] != delta for r in rows):
        raise ValueError("the rows use different delta")
    top = max([delta, *(r[key] / r["runs"] for r in rows for key in ("n_violation", "n_naive_violation"))])
    ticks = int(top / 0.1) + 1
    x_max = ticks * 0.1
    left, right, upper, pitch = 330, 830, 150, 44
    lower = upper + pitch * len(rows)

    def px(share):
        return left + share / x_max * (right - left)

    body = [
        text(20, 54, f"{source_line(data['source'])} Seed {data['seed_root']}."),
        text(20, 74, "A run breaks the target when the true error rate of its chosen cut-off is above X."),
        text(20, 94, "golden: cut-offs from fresh scores in every run. fixed: exact population quantiles."),
        rect(20, 108, 16, 14, BLUE), text(42, 120, "certificate (fixed testing order)"),
        rect(310, 108, 16, 14, ORANGE, BLACK), text(332, 120, "naive tuning"),
        line(470, 115, 500, 115, RED, 2, "8 5"), text(508, 120, f"delta = {delta:.2f}, the allowed share"),
    ]
    for i in range(ticks + 1):
        x = px(i * 0.1)
        body += [line(x, upper, x, lower, "#DDDDDD"), text(x, lower + 20, f"{i * 0.1:.1f}", anchor="middle")]
    for index, r in enumerate(rows):
        y = upper + index * pitch
        body += [
            text(20, y + 19, f"{r['scenario_id']}, {r['cutoff_mode']}: {r['n_tasks']} tasks, X {r['x']:.2f}"),
            text(20, y + 35, f"accuracy {r['accuracy']:.2f}, AUROC {r['auroc']:.2f}", 12),
        ]
        for offset, key, fill, stroke in ((6, "n_violation", BLUE, "none"), (23, "n_naive_violation", ORANGE, BLACK)):
            width = px(r[key] / r["runs"]) - left
            body += [rect(left, y + offset, width, 15, fill, stroke),
                     text(left + width + 6, y + offset + 12, f"{r[key]:,} of {r['runs']:,}", 12)]
    body += [line(left, upper, left, lower), line(px(delta), upper, px(delta), lower, RED, 2, "8 5"),
             text((left + right) / 2, lower + 44, "Share of simulated runs that break the target",
                  anchor="middle")]
    return document("How often naive tuning and the certificate break the target", lower + 64, body)


# --- 3: swap and alarm of one drill and one control stream -------------------------------------

def drill_figure(data: dict):
    """None when the file lacks a finished drill stream or a finished control stream."""
    done = [s for s in data["streams"] if s["status"] == "complete"]
    drill = next((s for s in done if s["kind"] == "drill"), None)
    control = next((s for s in done if s["kind"] == "control"), None)
    if drill is None or control is None:
        return None
    length = 2 * drill["swap_after"]  # ops.replay: the swap is after half of the stream
    left, right = 130, 920

    def px(position):
        return left + position / length * (right - left)

    body = [
        text(20, 54, f"{source_line('measured')} Live replay. First finished stream of each kind in the file."),
        text(20, 74, "Positions only: the result file does not hold the path of the CUSUM chart."),
    ]
    for y, stream in ((150, drill), (270, control)):
        alarm, swap = stream["alarm_seq"], stream["swap_after"]
        body += [text(20, y + 5, f"{stream['kind']} stream"), text(20, y + 23, stream["stream_id"], 11),
                 line(left, y, right if alarm is None else px(alarm), y, BLUE, 6)]
        if alarm is not None:
            body += [line(px(alarm), y, right, y, GREY, 6, "4 4"), diamond(px(alarm), y, 10, ORANGE)]
        if swap is not None:
            body += [line(px(swap), y - 24, px(swap), y + 14, BLACK, 2),
                     text(px(swap), y - 30, f"swap after {swap}", anchor="middle")]
        found = "no alarm" if alarm is None else (
            f"alarm at position {alarm} (audited decision {stream['alarm_audit']})")
        body += [text(left, y + 34, f"{found}; automated after the alarm: {stream['automated_after_alarm']}"),
                 text(left, y + 52, f"audited up to the alarm or the end: {stream['audited']}, "
                                    f"wrong: {stream['audited_wrong']}")]
    for i in range(5):
        x = px(length * i / 4)
        body += [line(x, 345, x, 350), text(x, 368, num(length * i / 4), anchor="middle")]
    body += [line(left, 345, right, 345),
             text((left + right) / 2, 390, "Position in the stream (decision number)", anchor="middle"),
             text(20, 420, "Solid blue: before any alarm. Dashed grey: after it. Diamond: alarm. Black tick: swap.")]
    return document("Swap and alarm in one drill stream and one control stream", 440, body)


# --- files --------------------------------------------------------------------------------------

FIGURES = (
    ("risk-coverage.svg", "results/detail/calibration-report-v1.json", risk_figure),
    ("target-breaks.svg", "sim/calibrations-v1.json", simulation_figure),
    ("drill-streams.svg", "results/detail/b18-drill.json", drill_figure),
)


def build(root: Path):
    """[(name, input path, SVG text or None)]."""
    built = []
    for name, source, draw in FIGURES:
        file = root / source
        svg = draw(json.loads(file.read_text(encoding="utf-8"))) if file.is_file() else None
        built.append((name, source, svg))
    return built


def main(argv=None, root: Path = BRIEF) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    bad = 0
    for name, source, svg in build(root):
        target = root / "figures" / name
        if svg is None:
            why = "has no finished drill and control stream" if (root / source).is_file() else "does not exist"
            print(f"{name}: not run ({source} {why})")
            if target.exists():
                print(f"{name}: a figure without its input is in figures/")
                bad += 1
        elif not args.check:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(svg.encode("utf-8"))
            print(f"{name}: written")
        elif target.is_file() and target.read_bytes() == svg.encode("utf-8"):
            print(f"{name}: unchanged")
        else:
            print(f"{name}: differs, run python tools/figures.py")
            bad += 1
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
