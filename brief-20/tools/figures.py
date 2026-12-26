"""The figures of TALK.md as SVG, from the committed files only.

    python tools/figures.py            write docs/figures/*.svg
    python tools/figures.py --check    exit 1 when a committed figure differs

A figure whose result file does not exist says "not run". The counting is that of
``make_tables.py``, so a figure and a table of the README cannot count differently.
The output has no time stamp and no random part.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

import make_tables as tables  # noqa: E402
from b20_drills.spec import DRILLS  # noqa: E402
from b20_grade.exact import cp_interval  # noqa: E402

WIDTH = 960
INK, MUTED, GRID, BLUE, GREY = "#1a1a1a", "#555555", "#cccccc", "#1f5f99", "#999999"


def text(x, y, value, size=14, anchor="start", colour=INK) -> str:
    return (f'<text x="{x}" y="{y}" font-size="{size}" text-anchor="{anchor}" '
            f'fill="{colour}">{escape(str(value))}</text>')


def rect(x, y, w, h, fill, stroke="none") -> str:
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}" stroke="{stroke}"/>'


def line(x1, y1, x2, y2, colour=INK) -> str:
    return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{colour}"/>'


def svg(title: str, parts: list[str], height: int, notes: list[str]) -> str:
    out = [text(20, 30, title, 18), *parts]
    for i, note in enumerate(notes):
        out.append(text(20, height + 20 * i, note, 12, colour=MUTED))
    total = height + 20 * len(notes)
    head = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{total}" '
            f'viewBox="0 0 {WIDTH} {total}" font-family="sans-serif">')
    return "\n".join([head, rect(0, 0, WIDTH, total, "#ffffff"), *out, "</svg>"]) + "\n"


def not_run(title: str, what: str, waits_for: str) -> str:
    parts = [rect(20, 50, WIDTH - 40, 180, "none", GREY),
             text(WIDTH // 2, 130, "not run", 40, "middle", GREY),
             text(WIDTH // 2, 170, what, 14, "middle", MUTED),
             text(WIDTH // 2, 195, f"waits for {waits_for}", 12, "middle", MUTED)]
    return svg(title, parts, 260, ["No value is drawn: the measurement has not happened."])


# --- what the committed files support today -----------------------------------

def screening(root: Path) -> str:
    detail = root / "results" / "detail"
    sets = [("analysis-v1", "b20-screen-v1"), ("analysis-dev-v1", "b20-screen-dev-v1")]
    counts = []
    for name, stem in sets:
        path = detail / f"{stem}.json"
        if not path.is_file():
            return not_run("Seed screening", "kept and tried candidates by family", f"{stem}.json")
        counts.append((name, json.loads(path.read_text(encoding="utf-8"))["rows"]))
    families = [r["family"] for r in counts[0][1]]
    parts, unit = [], 18
    for col, (name, rows) in enumerate(counts):
        x0 = 220 + 370 * col
        kept, tried = sum(r["kept"] for r in rows), sum(r["tried"] for r in rows)
        parts.append(text(x0, 60, f"{name}: {kept} kept of {tried} tried"))
        by_family = {r["family"]: r for r in rows}
        for i, family in enumerate(families):
            y = 75 + 26 * i
            r = by_family[family]
            parts.append(rect(x0, y, unit * r["kept"], 18, BLUE))
            parts.append(rect(x0 + unit * r["kept"], y, unit * (r["tried"] - r["kept"]), 18,
                              "#ffffff", GREY))
            parts.append(text(x0 + unit * r["tried"] + 8, y + 14, f"{r['kept']} of {r['tried']}", 12))
    parts += [text(200, 89 + 26 * i, f, 13, "end") for i, f in enumerate(families)]
    return svg("Seed screening: candidates kept (filled) and dropped (empty)", parts,
               75 + 26 * len(families) + 30,
               ["Sources: results/detail/b20-screen-v1.json and b20-screen-dev-v1.json; synthetic data.",
                "Outcomes of a selection by the reference and naive scripts, not rates."])


def mutant_counts(rows: list[dict], labels: dict) -> Counter:
    """Counted mutants by (family, type)."""
    return Counter((labels[r["task_id"]]["family"], r["type"])
                   for r in rows if r["status"] == "counted")


def mutants(root: Path) -> str:
    title = "Planted wrong analyses (mutants of analysis-v1) by family and type"
    rows = tables.read_ndjson(root / "results" / "detail" / "mutants-analysis-v1.ndjson")
    labels = tables.labels_of(root / "fixtures" / "labsim" / "v1" / "analysis-v1" / "labels.ndjson")
    if rows is None or labels is None:
        return not_run(title, "counted mutants", "mutants-analysis-v1.ndjson and the labels")
    counts = mutant_counts(rows, labels)
    families = sorted({f for f, _ in counts})
    types = sorted({t for _, t in counts}, key=lambda t: (t != tables.NAMED, t))
    total, most = sum(counts.values()), max(counts.values())
    step = 90
    parts = []
    for j, kind in enumerate(types):
        x = 220 + step * j
        # two header lines: the type names are too long for one
        words = kind.split("_")
        half = (len(words) + 1) // 2
        parts.append(text(x + step // 2, 60, " ".join(words[:half]), 11, "middle"))
        parts.append(text(x + step // 2, 74, " ".join(words[half:]), 11, "middle"))
    parts.append(text(220 + step * len(types) + 30, 74, "total", 11, "middle"))
    for i, family in enumerate(families):
        y = 85 + 26 * i
        parts.append(text(200, y + 17, family, 13, "end"))
        for j, kind in enumerate(types):
            x, n = 220 + step * j, counts[(family, kind)]
            parts.append(rect(x, y, step, 26, "#ffffff", GRID))
            if n:
                parts.append(rect(x + 1, y + 20, round((step - 2) * n / most), 5, BLUE))
                parts.append(text(x + step // 2, y + 16, n, 12, "middle"))
        row = sum(counts[(family, t)] for t in types)
        parts.append(text(220 + step * len(types) + 30, y + 17, row, 12, "middle"))
    bottom = 85 + 26 * len(families)
    parts.append(text(200, bottom + 17, "total", 13, "end"))
    for j, kind in enumerate(types):
        column = sum(counts[(f, kind)] for f in families)
        parts.append(text(220 + step * j + step // 2, bottom + 17, column, 12, "middle"))
    parts.append(text(220 + step * len(types) + 30, bottom + 17, total, 12, "middle"))
    discarded = Counter(r["discard_reason"] for r in rows if r["status"] != "counted")
    dropped = ", ".join(f"{n} {reason}" for reason, n in sorted(discarded.items())) or "none"
    return svg(title, parts, bottom + 50,
               ["Source: results/detail/mutants-analysis-v1.ndjson; synthetic data.",
                f"{total} counted of {len(rows)} attempts; discarded: {dropped}.",
                "Counts of constructed analyses. Whether the layer blocks them is figure 1."])


# --- the three figures of the talk --------------------------------------------

def layer(root: Path) -> str:
    title = "Figure 1. Analyses blocked by the verification layer"
    rows = tables.read_ndjson(root / "results" / "b20-verifier.ndjson")
    if rows is None:
        return not_run(title, "mutants and references: full layer beside the generic checks alone",
                       "results/b20-verifier.ndjson")
    c = tables.layer_counts(rows)
    bars = [("mutants, full layer", c["mutants_blocked"], c["mutants"], BLUE),
            ("mutants, generic checks alone", c["generic_mutants"], c["mutants"], GREY),
            ("references, full layer", c["references_blocked"], c["references"], BLUE),
            ("references, generic checks alone", c["generic_references"], c["references"], GREY)]
    x0, span = 260, 500
    parts = []
    for i, (label, k, n, colour) in enumerate(bars):
        y = 60 + 45 * i
        lo, hi = cp_interval(k, n)
        parts.append(text(x0 - 10, y + 17, label, 13, "end"))
        parts.append(rect(x0, y, round(span * k / n), 24, colour))
        a, b = round(x0 + span * lo), round(x0 + span * hi)
        parts += [line(a, y + 12, b, y + 12), line(a, y + 6, a, y + 18), line(b, y + 6, b, y + 18)]
        parts.append(text(x0 + span + 15, y + 17, f"{k} of {n}", 13))
    return svg(title, parts, 270,
               ["Bar: share of the count; whisker: exact 95 % interval. An interval over mutants "
                "treats mutants as independent.", tables.provenance(rows)])


def agent_contrast(root: Path) -> str:
    title = "Figure 2. Silent wrong answers, agent_first against agent_verified"
    rows = tables.read_ndjson(root / "results" / "b20-agent-contrast.ndjson")
    if rows is None:
        return not_run(title, "removed, added and lost correct answers on the same questions",
                       "results/b20-agent-contrast.ndjson")
    kept, dropped = tables.complete(rows, ("agent_first", "agent_verified"), 3)
    result = tables.contrast(kept["agent_first"], kept["agent_verified"])
    n = len(kept["agent_first"])
    bars = [("silent wrong removed", result["b"], BLUE), ("silent wrong added", result["c"], GREY),
            ("lost correct answers", result["lost"], GREY)]
    x0, span = 260, 500
    parts = []
    for i, (label, k, colour) in enumerate(bars):
        y = 60 + 45 * i
        parts.append(text(x0 - 10, y + 17, label, 13, "end"))
        parts.append(rect(x0, y, round(span * k / n) if n else 0, 24, colour))
        parts.append(text(x0 + (round(span * k / n) if n else 0) + 10, y + 17, f"{k} of {n}", 13))
    summary = (f"Exact McNemar p = {result['p']:.4f}; {len(dropped)} questions without all 3 trials "
               "are left out.")
    if len(dropped) > tables.MAX_INCOMPLETE:
        reading = "Too many questions are incomplete: descriptive only."
    else:
        reading = tables.reading(result)
    notes = [summary, reading]
    if result["guardrail_breached"]:
        notes.append("Guardrail breached: no statement that the layer helped overall.")
    return svg(title, parts, 220, notes + [tables.provenance(rows)])


def drill_rows(root: Path) -> list[dict]:
    """Drill results with a plan hash; a line without one is a test of the tool."""
    found = []
    for name in ("drills-local", "drills-local-heavy", "drills-lambda"):
        found += tables.read_ndjson(root / "results" / "detail" / f"{name}.ndjson") or []
    return [r for r in found if r["plan_sha256"]]


def drills(root: Path) -> str:
    title = "Figure 3. Sandbox drills: expected and observed"
    rows = drill_rows(root)
    if rows:
        tables.one_of(rows, "plan_sha256")
    columns = [(220, "local: expected"), (340, "local: observed"),
               (590, "lambda: expected"), (710, "lambda: observed")]
    parts = [text(x, 60, label, 12) for x, label in columns]
    y = 70
    for number, spec in sorted(DRILLS.items()):
        parts.append(line(20, y, WIDTH - 20, y, GRID))
        parts.append(text(200, y + 17, f"{number} {spec.name}", 13, "end"))
        height = 1
        for x, backend in ((220, "local"), (590, "lambda")):
            found = [r for r in rows if r["drill_no"] == number and r["backend"] == backend]
            height = max(height, len(found))
            if not found:
                parts.append(text(x, y + 17, spec.expected(backend), 12))
                parts.append(text(x + 120, y + 17, "not run", 12, colour=GREY))
            for i, r in enumerate(found):
                evidence = (f"ev:exec:{r['exec_ids'][0]}" if r["exec_ids"]
                            else f"ev:run:{r['run_id']}")
                parts.append(text(x, y + 17 + 30 * i, r["expected"], 12))
                parts.append(text(x + 120, y + 17 + 30 * i, r["status"], 12))
                parts.append(text(x + 120, y + 30 + 30 * i, evidence, 9, colour=MUTED))
        y += 36 if height == 1 else 30 * height + 6
    source = (f"Source: measured; plan_sha256 {rows[0]['plan_sha256'][:16]}." if rows
              else "No drill result is committed; only the expectations of b20_drills/spec.py.")
    return svg(title, parts, y + 30,
               ["The drills are a chosen list of attempts, not all ways out of the sandbox.", source])


FIGURES = {
    "screening.svg": screening,
    "mutants.svg": mutants,
    "fig1-layer.svg": layer,
    "fig2-agent-contrast.svg": agent_contrast,
    "fig3-drills.svg": drills,
}


def render(root: Path = ROOT) -> dict[str, str]:
    return {name: draw(root) for name, draw in FIGURES.items()}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    out = ROOT / "docs" / "figures"
    different = []
    for name, content in render().items():
        data, path = content.encode("utf-8"), out / name
        if args.check:
            if not path.is_file() or path.read_bytes() != data:
                different.append(name)
        else:
            out.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    if different:
        print("figures differ from the files: " + ", ".join(different), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
