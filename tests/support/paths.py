"""Stable repository paths independent of test module nesting."""
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[2]
