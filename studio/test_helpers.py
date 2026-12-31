"""Shared test sandbox helper so clean clones can run unittest without setup."""
from pathlib import Path

from .common import HERE

SANDBOX_ROOT = HERE.parent / ".ensemble-test-sandbox"


def ensure_work_dir():
    work = SANDBOX_ROOT / "work"
    work.mkdir(parents=True, exist_ok=True)
    return work
