"""Debian version comparison.

Debian versions follow ``[epoch:]upstream-version[-debian-revision]`` and are
ordered by a rule that is almost, but not quite, like semantic versioning:

* an epoch (before the first ``:``) dominates everything else;
* ``~`` sorts *before* every other character, including the empty string, so
  ``1.0~rc1 < 1.0`` -- this is how release candidates stay behind the release;
* runs of digits compare numerically, runs of letters compare by ASCII, and
  letters sort before non-letters;
* the debian revision (after the last ``-``) is compared only when the upstream
  versions are equal.

Two representations are provided:

* :class:`DebVersion` -- the normal comparison, used by the collector;
* :func:`sort_tokens` -- the same ordering encoded as integers, so the site can
  replay it in TypeScript without a second implementation of these rules.
"""

from __future__ import annotations

import re
from functools import total_ordering

# Token rank, from lowest to highest. The order is chosen so that comparing two
# token lists element by element reproduces the character-by-character rule of
# dpkg's ``verrevcmp``:
#
#   dpkg's order():  '~' -> -1,  end-of-string -> 0,  digit -> 0,
#                    letter -> ord(c),  anything else -> ord(c) + 256
#
# A digit and end-of-string share rank 0 in dpkg's *character* phase, but the
# subsequent numeric phase then decides in favour of the digit, so a digit must
# rank above end-of-string. A digit must still rank below a letter.
_TILDE = 0
_END = 1
_NUMBER = 2
_CHAR = 3

_ANCHOR_RE = re.compile(r"^[0-9]")


def _split_version(version: str) -> tuple[int, str, str]:
    """Split into ``(epoch, upstream, revision)``; missing parts are 0 / ''."""
    version = version.strip()
    if not version:
        raise ValueError("empty version")

    epoch = 0
    if ":" in version:
        epoch_str, _, version = version.partition(":")
        if not epoch_str.isdigit():
            raise ValueError(f"invalid epoch in version {version!r}")
        epoch = int(epoch_str)

    # The revision is everything after the *last* hyphen; a version with no
    # hyphen has no revision, which sorts before any real revision.
    revision = ""
    if "-" in version:
        version, _, revision = version.rpartition("-")

    if not version:
        raise ValueError("version has an empty upstream part")

    return epoch, version, revision


def _char_order(char: str) -> int:
    """Map a character to its sort position, matching dpkg's ``order()``."""
    if char == "":
        return 0
    if char == "~":
        return -1
    if char.isdigit():
        # A digit reached in the character phase compares as "nothing"; the
        # numeric phase then decides. Matching dpkg here matters for versions
        # that do not start with a digit.
        return 0
    if char.isalpha():
        return ord(char)
    # Punctuation sorts after letters; the offset keeps the ranges disjoint.
    return ord(char) + 256


def _digits_end(text: str, start: int) -> int:
    end = start
    while end < len(text) and text[end].isdigit():
        end += 1
    return end


def _compare_part(left: str, right: str) -> int:
    """Compare one version part using dpkg's algorithm."""
    i = j = 0
    while i < len(left) or j < len(right):
        # Character phase: runs while either side is at a non-digit.
        while (i < len(left) and not left[i].isdigit()) or (
            j < len(right) and not right[j].isdigit()
        ):
            lc = left[i] if i < len(left) else ""
            rc = right[j] if j < len(right) else ""
            order_l = _char_order(lc)
            order_r = _char_order(rc)
            if order_l != order_r:
                return -1 if order_l < order_r else 1
            i += 1
            j += 1

        # Numeric phase: strip leading zeros, compare the remaining digits.
        l_start, r_start = i, j
        i = _digits_end(left, i)
        j = _digits_end(right, j)
        l_digits = left[l_start:i].lstrip("0")
        r_digits = right[r_start:j].lstrip("0")

        if len(l_digits) != len(r_digits):
            return -1 if len(l_digits) < len(r_digits) else 1
        if l_digits != r_digits:
            return -1 if l_digits < r_digits else 1

    return 0


@total_ordering
class DebVersion:
    """A comparable Debian version."""

    __slots__ = ("raw", "epoch", "upstream", "revision")

    def __init__(self, version: str) -> None:
        self.raw = version
        self.epoch, self.upstream, self.revision = _split_version(version)

    def _cmp(self, other: "DebVersion") -> int:
        if self.epoch != other.epoch:
            return -1 if self.epoch < other.epoch else 1
        result = _compare_part(self.upstream, other.upstream)
        if result != 0:
            return result
        return _compare_part(self.revision, other.revision)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, DebVersion):
            return NotImplemented
        return self._cmp(other) == 0

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, DebVersion):
            return NotImplemented
        return self._cmp(other) < 0

    def __hash__(self) -> int:
        return hash(self.raw)

    def __repr__(self) -> str:
        return f"DebVersion({self.raw!r})"


def compare(left: str, right: str) -> int:
    """Compare two version strings; returns -1, 0 or 1."""
    return DebVersion(left)._cmp(DebVersion(right))
