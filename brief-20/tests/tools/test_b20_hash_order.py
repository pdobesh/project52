"""The hash of the sources is over the lines in the order of the POSIX paths, on every system."""

import hashlib

from evals import run_suite


def test_the_order_of_the_lines_does_not_depend_on_the_system(tmp_path):
    # Windows compares paths without case and both systems by component: each of these differs from a
    # comparison of the strings.
    names = ["a/b.py", "a.py", "B.py", "c.py"]
    for name in names:
        path = tmp_path / "src" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(name.encode())
    lines = "".join(f"{hashlib.sha256(name.encode()).hexdigest()}  src/{name}\n" for name in sorted(names))
    assert run_suite.source_sha256(tmp_path, ["src"]) == hashlib.sha256(lines.encode()).hexdigest()
    assert sorted(names) == ["B.py", "a.py", "a/b.py", "c.py"]
