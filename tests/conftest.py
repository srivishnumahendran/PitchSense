"""Shared pytest setup: make ``app/`` and ``scripts/`` importable."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# app/ must win: scripts/ has its own (training) constants.py.
for p in (ROOT / "scripts", ROOT, ROOT / "app"):
    if str(p) in sys.path:
        sys.path.remove(str(p))
    sys.path.insert(0, str(p))
