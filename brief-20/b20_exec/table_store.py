"""Pick a table set by its ID and read the declared tables, checked against ``SHA256SUMS``.

A folder holds ``SHA256SUMS`` (lines ``<sha256>  <path>``), ``data/<table_set_id>/<name>.csv`` and
the rows that name the sets: ``tasks.ndjson`` (``task_id``, ``tables``) of a frozen or dev set,
``sets.ndjson`` (``table_set_id``, ``question_id``, ``tables``) of fresh sets. ``tables`` holds
``name`` and ``path``. No table is opened before ``load``. Standard library only.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

PATH_RE = re.compile(r"data/([0-9a-f]{16})/([a-z][a-z0-9_]{0,31})\.csv\Z")


class TableError(ValueError):
    """The set does not belong to the question, a table is unknown or its hash differs."""


class TableStore:
    def __init__(self, *folders):
        self._sets: dict[str, tuple[str, Path, dict[str, str]]] = {}
        self._sums: dict[Path, dict[str, str]] = {}
        for folder in map(Path, folders):
            self._add(folder)

    def _add(self, folder: Path) -> None:
        lines = (folder / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
        self._sums[folder] = {path: digest for digest, path in
                              (line.split("  ", 1) for line in lines if line)}
        for index, key in (("tasks.ndjson", "task_id"), ("sets.ndjson", "question_id")):
            path = folder / index
            if not path.is_file():
                continue
            for line in path.read_text(encoding="utf-8").splitlines():
                if not line:
                    continue
                row = json.loads(line)
                tables, set_ids = {}, set()
                for entry in row["tables"]:
                    match = PATH_RE.match(entry["path"])
                    if not match or match.group(2) != entry["name"]:
                        raise TableError("a table path of the index has an unexpected form")
                    set_ids.add(match.group(1))
                    tables[entry["name"]] = entry["path"]
                if len(set_ids) != 1:
                    raise TableError("the tables of one row lie in different sets")
                set_id = set_ids.pop()
                if set_id in self._sets:
                    raise TableError("a table set is listed twice")
                self._sets[set_id] = (row[key], folder, tables)

    def names(self, question_id: str, table_set_id: str) -> list[str]:
        found = self._sets.get(table_set_id)
        if found is None or found[0] != question_id:
            raise TableError("the table set does not belong to the question")
        return sorted(found[2])

    def load(self, question_id: str, table_set_id: str, names=None) -> dict[str, str]:
        """``{name: CSV text}`` of the declared tables (all of them when ``names`` is None)."""
        known = self.names(question_id, table_set_id)
        wanted = known if names is None else sorted(set(names))
        if not wanted or not set(wanted) <= set(known):
            raise TableError("an unknown table is declared")
        _, folder, tables = self._sets[table_set_id]
        out = {}
        for name in wanted:
            relative = tables[name]
            try:
                data = (folder / relative).read_bytes()
                text = data.decode("ascii")
            except (OSError, UnicodeError):
                raise TableError("a table cannot be read") from None
            if hashlib.sha256(data).hexdigest() != self._sums[folder].get(relative):
                raise TableError("the hash of a table differs from SHA256SUMS")
            out[name] = text
        return out
