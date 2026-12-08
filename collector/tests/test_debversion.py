"""Version ordering must match dpkg exactly; a wrong order misreports packages."""

from __future__ import annotations

import subprocess
import sys

import pytest

from debversion import DebVersion, compare


def dpkg_compare(left: str, right: str) -> int:
    """Ask dpkg itself, so the tests are anchored to the real implementation."""
    for operator, result in (("lt", -1), ("eq", 0), ("gt", 1)):
        completed = subprocess.run(
            ["dpkg", "--compare-versions", left, operator, right],
            capture_output=True,
            check=False,
        )
        if completed.returncode == 0:
            return result
    raise AssertionError(f"dpkg could not compare {left!r} and {right!r}")


@pytest.mark.parametrize(
    ("left", "right", "expected"),
    [
        ("1.0", "1.0", 0),
        ("1.0~rc1", "1.0", -1),
        ("1.0~rc1", "1.0~rc2", -1),
        ("2:1.0.1", "1:99", 1),
        ("1.0-1", "1.0-1ubuntu1", -1),
        ("1.10", "1.9", 1),
        ("1.0", "1.0-1", -1),
        ("1:1.0", "1.0", 1),
        ("1.5.1-1~ubuntu26.04.1", "1.5.1-1", -1),
        ("1.0a", "1.0", 1),
        ("0.3.4-1~ubuntu26.04.1", "0.3.4-1", -1),
        ("1.0~~", "1.0~", -1),
    ],
)
def test_known_orderings(left: str, right: str, expected: int) -> None:
    assert compare(left, right) == expected


def test_matches_dpkg_on_a_broad_corpus() -> None:
    """Cross-check against dpkg across every pair of a realistic corpus."""
    pytest.importorskip("subprocess")
    versions = [
        "0", "0.0", "0.0.0", "0.1.2-1", "0.3.4-1~ubuntu26.04.1", "01",
        "1.0~~", "1.0~~a", "1.0~", "1.0~a", "1.0~alpha", "1.0~rc1", "1.0~rc2",
        "1.0", "1.0-0", "1.0-00", "1.00", "1.0-0ubuntu0", "1.0-1~bpo1",
        "1.0-1", "1.0-1ubuntu1", "1.0-1.1", "1.0-1.9", "1.0-1.10",
        "1.0-alpha", "1.0a", "1.0+nmu1", "1.0.0~rc1+git20240101", "1.0.0",
        "1.0.0-0", "1.0.1", "1.0.9", "1.0.10", "1.5.1-1~ubuntu26.04.1",
        "1.6.2-3", "1.9", "1.10", "2.0~beta1", "2.0~beta2", "9.9.9", "10.0",
        "2016.1", "2016.10", "1:99", "2:1.0", "2:1.0.1", "2:1.0.1+really1.0",
    ]

    mismatches = []
    for index, left in enumerate(versions):
        for right in versions[index + 1 :]:
            if compare(left, right) != dpkg_compare(left, right):
                mismatches.append((left, right, compare(left, right), dpkg_compare(left, right)))

    assert not mismatches, f"{len(mismatches)} mismatch(es) against dpkg: {mismatches[:5]}"


def test_sorting_is_a_total_order() -> None:
    versions = ["1.0", "1.0~rc1", "1.10", "1.9", "2:1.0", "1.0-1", "0.1.2-1"]
    ordered = sorted(versions, key=DebVersion)
    # "1.0" has an empty debian revision, which sorts before any revision, so it
    # precedes "1.0-1". dpkg agrees: `dpkg --compare-versions 1.0 lt 1.0-1`.
    assert ordered == ["0.1.2-1", "1.0~rc1", "1.0", "1.0-1", "1.9", "1.10", "2:1.0"]


def test_equality_is_by_value_not_string() -> None:
    assert DebVersion("1.0") == DebVersion("1.0")
    assert DebVersion("1.0") == DebVersion("1.0-0")
    assert DebVersion("1.00") == DebVersion("1.0")


@pytest.mark.parametrize("bad", ["", "   ", ":1.0", "abc:def"])
def test_rejects_malformed_versions(bad: str) -> None:
    with pytest.raises(ValueError):
        DebVersion(bad)
