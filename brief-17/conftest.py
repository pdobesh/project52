"""Puts brief-17/ on sys.path so that the b17_* packages and tools/ import in tests."""

import sys
from pathlib import Path

ROOT = str(Path(__file__).resolve().parent)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
