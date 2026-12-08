"""Shared pytest configuration for the collector tests.

The tests are deliberately offline: every network call is replaced with a
fixture, so `pytest` runs in one second and cannot fail because the apt host is
slow. `FIXTURES` points at captured real data.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

# The collector modules live one level up and are imported as top-level modules
# (``from control import ...``), matching how collect.py runs.
COLLECTOR_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(COLLECTOR_DIR))

FIXTURES = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture
def fixtures() -> Path:
    return FIXTURES


@pytest.fixture
def packages_text(fixtures: Path) -> str:
    return (fixtures / "Packages").read_text(encoding="utf-8")


@pytest.fixture
def release_text(fixtures: Path) -> str:
    return (fixtures / "Release").read_text(encoding="utf-8")
