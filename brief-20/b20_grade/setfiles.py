"""The files of a set, shared by ``freeze`` and ``fresh``.

IDs and seeds come from ``traps/seed.py`` and lines from ``b20_traps.csvout``, the only writer;
``SHA256SUMS`` is sorted by path (ds-interfaces-v1.md, section 4).
"""

from __future__ import annotations

import json
from pathlib import Path

from b20_traps.csvout import ndjson_bytes, sha256_hex
from b20_traps.family import ROOT_SEED, seed

MANIFEST = "manifest.json"
SUMS = "SHA256SUMS"


def task_id(taskset_id: str, number: int) -> str:
    return seed.task_id_for(taskset_id, number)


def table_set_id(taskset_id: str, number: int) -> str:
    return seed.table_set_id_for(taskset_id, number)


def order(taskset_id: str, purpose: str, n: int) -> list[int]:
    """The order of the questions after the screen, so that IDs do not go family by family."""
    rng = seed.rng_for(ROOT_SEED, "analysis", taskset_id, f"{purpose}-order", "0")
    return [int(i) for i in rng.permutation(n)]


def write_ndjson(path: Path, rows) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(ndjson_bytes(rows))


def read_ndjson(path: Path) -> list[dict]:
    text = Path(path).read_bytes().decode("utf-8")
    return [json.loads(line) for line in text.split("\n") if line]


def write_tables(folder: Path, set_id: str, tables: dict) -> list[dict]:
    """``data/<table_set_id>/<name>.csv`` and the ``tables[]`` of the row that names them."""
    entries = []
    for name, text in sorted(tables.items()):
        relative = f"data/{set_id}/{name}.csv"
        data = text.encode("utf-8")
        path = Path(folder) / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        entries.append({"name": name, "path": relative, "sha256": sha256_hex(data),
                        "rows": max(data.count(b"\n") - 1, 0)})
    return entries


def sha256_file(path: Path) -> str:
    return sha256_hex(Path(path).read_bytes())


def content_files(folder: Path) -> list[str]:
    folder = Path(folder)
    names = (p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())
    return sorted(n for n in names if n not in (MANIFEST, SUMS))


def write_sums(folder: Path) -> None:
    folder = Path(folder)
    lines = "".join(f"{sha256_file(folder / n)}  {n}\n" for n in content_files(folder))
    (folder / SUMS).write_bytes(lines.encode())
