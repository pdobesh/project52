"""Counts from the public tables, computed by the caller. No cell value leaves this module."""
from b20_exec import relations


def data_profile(tables, dictionary):
    """tables: {name: CSV text}. Returns only counts keyed by 'table.column'."""
    parsed = {name: relations.parse_table(text) for name, text in tables.items()}

    def cells(ref):
        header, rows = parsed.get(ref[0], ([], []))
        if ref[1] not in header:
            return []
        j = header.index(ref[1])
        return [row[j] for row in rows]

    out = {"sentinels": {}, "max_rows_per_cluster": {}, "censored_rows": {}}
    for entry in dictionary.get("sentinels", []) or []:
        ref = relations.find_column(dictionary, entry["column"])
        if ref:
            out["sentinels"]["%s.%s" % ref] = sum(
                1 for c in cells(ref) if any(relations._same(c, v) for v in entry["values"]))
    cluster = relations.cluster_ref(dictionary)
    if cluster:
        counts = {}
        for cell in cells(cluster):
            if cell != "":
                counts[cell] = counts.get(cell, 0) + 1
        out["max_rows_per_cluster"]["%s.%s" % cluster] = max(counts.values(), default=0)
    for entry in dictionary.get("flags", []) or []:
        ref = relations.find_column(dictionary, entry["column"])
        if ref:
            event = entry.get("event_value", 1)
            out["censored_rows"]["%s.%s" % ref] = sum(
                1 for c in cells(ref) if not relations._same(c, event))
    return out
