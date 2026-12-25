"""Build the static results site.

    PYTHONPATH=brief-16 python brief-16/site/build.py            writes docs/site/index.html
    PYTHONPATH=brief-16 python brief-16/site/build.py --check    fails when the committed page is not current

Reads brief-NN/results/*.ndjson (eval-result-v1) and brief-16/fixtures/real/. The same input gives the same
bytes: no clock, no commit hash. A line that breaks the schema stops the build.
"""

import argparse
import hashlib
import json
import sys
from collections import Counter, defaultdict
from decimal import Decimal
from html import escape
from pathlib import Path

from jsonschema import Draft202012Validator

from analysis.reanalysis import COLUMNS, analyse, cells
from evalstats import cp_interval, task_outcomes
from evalstats.report import load_sets, task_passes

ROOT = Path(__file__).resolve().parents[2]
BRIEFS = ("16", "17", "18", "19", "20")
SOURCES = {
    "real": "Results of an earlier brief on its own task set, taken over.",
    "measured": "The system under test really ran on the task; the task may be synthetic.",
    "sim": "The simulator drew the outcome. It says something about the methods, not about a model or agent.",
}
OUTCOMES = ("correct", "wrong", "trap", "no_answer", "escalated")
TUNING = "b17-prompt-dev-"
FOOTER = (
    "The simulation tests the methods, not the agent. Rates hold for labsim v1 or the named set. The unit is "
    "the task. A difference below the detectable difference is not interpreted."
)
STYLE = (
    "body{font:16px/1.5 system-ui,sans-serif;max-width:70rem;margin:2rem auto;padding:0 1rem;"
    "color:#1b1b1b;background:#fff}"
    "table{border-collapse:collapse;margin:.5rem 0}th,td{border:1px solid #bbb;padding:.3rem .6rem;text-align:left}"
    "th{background:#f0f0f0}caption{text-align:left;font-weight:600;padding:.3rem 0}"
    ".wide{overflow-x:auto}.note{color:#444}code{overflow-wrap:anywhere}"
)


def read_results(root):
    """{(source, suite_id): [rows]} and the list of input files."""
    schema = json.loads((root / "brief-16/contracts/eval-result-v1.schema.json").read_text(encoding="utf-8"))
    check = Draft202012Validator(schema)
    groups, inputs = defaultdict(list), []

    def add(rows, name, data):
        for number, row in enumerate(rows, start=1):
            error = next(check.iter_errors(row), None)
            if error:
                raise ValueError(f"{name}, line {number}: {error.message[:200]}")
            groups[row["source"], row["suite_id"]].append(row)
        inputs.append((name, len(rows), hashlib.sha256(data).hexdigest()))

    for brief in BRIEFS:
        for path in sorted((root / f"brief-{brief}" / "results").glob("*.ndjson")):
            name, data = path.relative_to(root).as_posix(), path.read_bytes()
            rows = [json.loads(line) for line in data.decode("utf-8").splitlines() if line.strip()]
            if any(row.get("source") == "real" for row in rows):
                raise ValueError(f"{name}: results with the source real need a provenance file in fixtures/real")
            add(rows, name, data)
    real = root / "brief-16/fixtures/real"
    origins = {}
    if any(real.glob("*.ndjson")):
        for meta, rows in load_sets(real):
            if {row["source"] for row in rows} != {"real"}:
                raise ValueError(f"{meta['file']}: only the source real belongs in fixtures/real")
            path = real / meta["file"]
            add(rows, path.relative_to(root).as_posix(), path.read_bytes())
            origins[meta["suite_id"]] = meta
    return groups, inputs, origins


def html_table(caption, head, body):
    """`body` holds rows of plain text; everything is escaped here."""
    out = ['<div class="wide"><table>', f"<caption>{escape(caption)}</caption>"]
    out.append("<tr>" + "".join(f'<th scope="col">{escape(cell)}</th>' for cell in head) + "</tr>")
    out += ["<tr>" + "".join(f"<td>{escape(str(cell))}</td>" for cell in row) + "</tr>" for row in body]
    return "\n".join([*out, "</table></div>"])


def span(interval):
    return f"{interval[0]:.2f} to {interval[1]:.2f}"


def suite_table(source, suite, rows):
    outcomes, passes = task_outcomes(rows), task_passes(rows)
    body = []
    for arm in sorted(outcomes):
        mine = [row for row in rows if row["arm"] == arm]
        n, k = len(passes[arm]), sum(passes[arm].values())
        counts = Counter(row["outcome"] for row in mine)
        body.append((
            arm,
            f"{k} of {n}",
            span(cp_interval(k, n)),
            len(mine),
            ", ".join(f"{name} {counts[name]}" for name in OUTCOMES if counts[name]),
            sum(row["violation"] for row in mine),
            f"{sum(Decimal(row['cost_usd']) for row in mine):.6f}",
        ))
    head = ("Arm", "Passed, k of n units", "95% interval", "Trials", "Outcomes of the trials", "Violations", "Cost, USD")
    return html_table(f"{suite}. Source: {source}. Interval: cp_interval.", head, body)


def real_table(meta, rows):
    """The table "Real sets" of brief-16/analysis/reanalysis.py."""
    body = [cells(item) for item in analyse(meta, rows)]
    return html_table(f"Re-analysis of {meta['suite_id']}. Source: real. Intervals: named in the columns.", COLUMNS, body)


def section(source, meaning, groups, origins):
    out = [f'<section id="{source}">', f"<h2>Source: {source}</h2>", f'<p class="note">{escape(meaning)}</p>']
    suites = sorted(suite for kind, suite in groups if kind == source)
    if not suites:
        out.append("<p>No results yet.</p>")
    for suite in suites:
        rows = groups[source, suite]
        out.append(f"<h3>{escape(suite)}</h3>")
        if suite.startswith(TUNING):
            out.append(f"<p>{len(rows)} lines from tuning a prompt. They are not a score, so none is shown.</p>")
            continue
        if suite in origins and source == "real":
            meta = origins[suite]
            paths = ", ".join(item["path"] for item in meta["sources"])
            text = f"{meta['title']}: {meta['repository']}, commit {meta['commit']}, {paths}."
            out.append(f"<p>{escape(text)}</p>")
        plans = sorted({row["plan_sha256"] or "none" for row in rows})
        kind = "synthetic" if all(row["synthetic"] for row in rows) else "not all synthetic"
        out.append(f"<p>Task data: {kind}. Analysis plan: <code>{escape(', '.join(plans))}</code>.</p>")
        out.append(suite_table(source, suite, rows))
        if suite in origins and source == "real":
            out.append(real_table(origins[suite], rows))
    return "\n".join([*out, "</section>"])


def build(root=ROOT):
    groups, inputs, origins = read_results(root)
    have = {name.split("/")[0] for name, _, _ in inputs if "/results/" in name}
    missing = [f"Brief {brief}" for brief in BRIEFS if f"brief-{brief}" not in have]
    out = [
        "<!DOCTYPE html>",
        '<html lang="en">',
        "<head>",
        '<meta charset="utf-8">',
        "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'\">",
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        "<title>Results of Briefs 16 to 20</title>",
        f"<style>{STYLE}</style>",
        "</head>",
        "<body>",
        "<h1>Results of Briefs 16 to 20</h1>",
        "<p>Three kinds of results, each in its own section and never pooled: real, measured and sim.</p>",
        "<p>A unit is a task, question, stream or drill run. A unit passes when more than half of its trials are "
        "correct. Intervals are over units, never over trials.</p>",
    ]
    if missing:
        out.append(f"<p>No results yet from: {', '.join(missing)}.</p>")
    out += [section(source, meaning, groups, origins) for source, meaning in SOURCES.items()]
    out += ["<section>", "<h2>Input files</h2>"]
    if inputs:
        head = ("File", "Lines", "SHA-256")
        out.append(html_table("Files this page was built from", head, inputs))
    else:
        out.append("<p>No result files yet.</p>")
    out += ["</section>", f"<footer><p>{escape(FOOTER)}</p></footer>", "</body>", "</html>"]
    return "\n".join(out) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="compare with the committed page, write nothing")
    args = parser.parse_args()
    target, page = ROOT / "docs/site/index.html", build().encode("utf-8")
    if args.check:
        if not target.is_file() or target.read_bytes() != page:
            sys.exit("docs/site/index.html is not current: run brief-16/site/build.py")
        print("docs/site/index.html is current")
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(page)
    print(f"docs/site/index.html: {len(page)} bytes")


if __name__ == "__main__":
    main()
