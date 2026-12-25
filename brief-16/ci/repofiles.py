"""Which files the checks read. Standard library only: brief_job.py runs in the environment of every brief."""

from __future__ import annotations

import subprocess
from pathlib import Path

BRIEFS = (16, 17, 18, 19, 20)


def repo_files(root):
    """Tracked files and files that are neither tracked nor ignored, as far as they are on disk."""
    out = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=root, capture_output=True, check=True,
    ).stdout.decode("utf-8")
    return sorted({n for n in out.split("\0") if n and (Path(root) / n).is_file()})
