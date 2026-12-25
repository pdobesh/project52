import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from b17_data import snapshot, taskset  # noqa: E402
from b17_data.canonical import dumps, sha256_hex  # noqa: E402

COMMIT = "0" * 40


def make_tasks():
    tasks = []
    for n, split in enumerate(["train", "train", "calibration", "test", "holdout"]):
        for variant in (1, 2):
            row = {"task_id": sha256_hex(f"t{n}{variant}".encode())[:16],
                   "group_id": sha256_hex(f"g{n}".encode())[:16], "variant_no": variant,
                   "split": split, "service": "api", "ts": "2027-01-04T08:15:00Z",
                   "summary": "api: latency above baseline"}
            row.update({f"x_{i:02d}": n + variant / 7 for i in range(1, 11)})
            row.update({f"f_{i:02d}": i / 3 for i in range(1, 7)})
            tasks.append(row)
    return tasks


def write_set(root, tasks):
    """A tiny task set in `root`; returns its lock entry."""
    root.mkdir(parents=True, exist_ok=True)
    main = [t for t in tasks if t["split"] != "holdout"]
    content = {
        "dgp.yaml": "classes: []\n",
        "tasks.ndjson": "".join(dumps(t) + "\n" for t in main),
        "tasks.holdout.ndjson": "".join(dumps(t) + "\n" for t in tasks if t["split"] == "holdout"),
        "labels.ndjson": "".join(dumps({"task_id": t["task_id"], "fault_class": "crash_loop",
                                        "label_observed": "crash_loop"}) + "\n" for t in main),
    }
    for name, text in content.items():
        (root / name).write_bytes(text.encode())
    sums = "".join(f"{sha256_hex(content[n].encode())}  {n}\n" for n in sorted(content)).encode()
    (root / "SHA256SUMS").write_bytes(sums)
    splits = {}
    for t in tasks:
        splits[t["split"]] = splits.get(t["split"], 0) + 1
    entry = {"taskset_id": "tiny-v1", "taskset_sha256": sha256_hex(sums)}
    (root / "manifest.json").write_text(dumps({**entry, "splits": splits, "synthetic": True}),
                                        encoding="utf-8")
    return entry


class SnapshotTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def build(self, name, tasks):
        entry = write_set(self.tmp / name, tasks)
        return snapshot.build(self.tmp / name, self.tmp / f"{name}-out", COMMIT, entry)

    def test_canonical(self):
        self.assertEqual(dumps({"b": 0.12345678, "a": ["é", True]}), '{"a":["é",true],"b":0.123457}')

    def test_labels_only_for_train_and_test(self):
        manifest = self.build("a", make_tasks())
        self.assertEqual(manifest["split_counts"],
                         {"calibration": 2, "holdout": 2, "test": 2, "train": 4})
        self.assertEqual(manifest["snapshot_id"], manifest["row_hash_sorted"][:16])
        for item in manifest["files"]:
            data = (self.tmp / "a-out" / item["path"]).read_bytes()
            self.assertEqual(sha256_hex(data), item["sha256"])
            self.assertNotIn(b"\r", data)
            for line in data.decode().splitlines():
                row = json.loads(line)
                self.assertEqual("label_observed" in row, row["split"] in ("train", "test"))
                self.assertNotIn("fault_class", row)

    def test_negative_zero_is_zero(self):
        self.assertEqual(dumps([-0.0, -1e-9]), dumps([0.0, 0.0]))

    def test_load_keeps_no_calibration_labels(self):
        tasks = make_tasks()
        entry = write_set(self.tmp / "a", tasks)
        data = taskset.load(self.tmp / "a", entry)
        self.assertEqual(set(data.labels),
                         {t["task_id"] for t in tasks if t["split"] in ("train", "test")})

    def test_order_does_not_matter_but_values_do(self):
        first = self.build("a", make_tasks())
        self.assertEqual(self.build("b", make_tasks()[::-1]), first)
        changed = make_tasks()
        changed[0]["x_01"] += 0.5
        other = self.build("c", changed)
        self.assertNotEqual(other["snapshot_id"], first["snapshot_id"])
        self.assertEqual(other["schema_sha256"], first["schema_sha256"])

    def test_group_overlap_including_holdout_fails(self):
        for index in (4, 8):  # a calibration and a holdout row move into a train group
            tasks = make_tasks()
            tasks[index]["group_id"] = tasks[0]["group_id"]
            with self.assertRaisesRegex(snapshot.SnapshotError, "group_overlap"):
                self.build(f"o{index}", tasks)

    def test_changed_input_fails(self):
        root = self.tmp / "a"
        entry = write_set(root, make_tasks())
        with self.assertRaisesRegex(taskset.TaskSetError, "lock entry"):
            taskset.load(root, {**entry, "taskset_sha256": "0" * 64})
        with (root / "tasks.ndjson").open("ab") as handle:
            handle.write(b"\n")
        with self.assertRaisesRegex(taskset.TaskSetError, "changed file"):
            taskset.load(root, entry)


if __name__ == "__main__":
    unittest.main()
