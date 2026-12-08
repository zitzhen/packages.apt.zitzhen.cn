#!/usr/bin/env python3
"""Validate collected data before the site is built.

CI runs this between ``collect`` and ``build``. Its job is to catch the failure
modes that would otherwise ship a broken site:

* an empty or missing package list (a bad deploy is worse than a red build);
* a package whose download fields are missing, so every link on its page 404s;
* a package whose name would break the URL scheme;
* detail documents that do not match the summary (a stale run);
* duplicates: the same name twice would silently render one page twice.

Exit status is non-zero on any error, so the workflow stops before publishing.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# Debian package names, per policy: lowercase alphanumerics plus "+", "-", ".".
PACKAGE_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9+.-]+$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
VALID_FILE_STATUS = {"ok", "unavailable"}
VALID_CHANGELOG_STATUS = {"ok", "missing", "truncated", "unavailable"}

REQUIRED_PACKAGE_FIELDS = (
    "source",
    "suite",
    "name",
    "version",
    "architecture",
    "section",
    "filename",
    "sha256",
    "debBytes",
    "installedSizeKb",
    "shortDescription",
    "filesStatus",
    "changelogStatus",
)


class Problems:
    """Collects errors and warnings so one run reports everything at once."""

    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warnings: list[str] = []

    def error(self, message: str) -> None:
        self.errors.append(message)

    def warn(self, message: str) -> None:
        self.warnings.append(message)

    def report(self) -> int:
        for message in self.warnings:
            print(f"warning: {message}", file=sys.stderr)
        for message in self.errors:
            print(f"error: {message}", file=sys.stderr)
        if self.errors:
            print(f"validation failed with {len(self.errors)} error(s)", file=sys.stderr)
            return 1
        print("validation passed", file=sys.stderr)
        return 0


def validate(data_root: Path) -> Problems:
    problems = Problems()
    summary_path = data_root / "packages.json"

    if not summary_path.is_file():
        problems.error(f"{summary_path} does not exist; run the collector first")
        return problems

    try:
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        problems.error(f"{summary_path} is not valid JSON: {error}")
        return problems

    packages = summary.get("packages")
    if not isinstance(packages, list) or not packages:
        problems.error("packages.json contains no packages")
        return problems

    sources = summary.get("sources")
    if not isinstance(sources, list) or not sources:
        problems.error("packages.json lists no sources")

    seen: set[tuple[str, str]] = set()

    for package in packages:
        label = package.get("name", "<unnamed>")

        for field in REQUIRED_PACKAGE_FIELDS:
            if field not in package:
                problems.error(f"{label}: missing field {field!r}")

        name = package.get("name", "")
        if not PACKAGE_NAME_RE.match(name):
            problems.error(f"{label}: name is not a valid Debian package name")

        key = (package.get("source", ""), name)
        if key in seen:
            problems.error(f"{label}: duplicate package for source {key[0]!r}")
        seen.add(key)

        if not package.get("version"):
            problems.error(f"{label}: empty version")

        sha = package.get("sha256", "")
        if not SHA256_RE.match(sha):
            problems.error(f"{label}: sha256 is not a 64-character hex digest")

        filename = package.get("filename", "")
        if not filename.startswith("pool/"):
            problems.error(f"{label}: filename does not point into pool/: {filename!r}")

        if package.get("debBytes", 0) <= 0:
            problems.error(f"{label}: debBytes must be positive")

        if package.get("filesStatus") not in VALID_FILE_STATUS:
            problems.error(f"{label}: invalid filesStatus {package.get('filesStatus')!r}")

        if package.get("changelogStatus") not in VALID_CHANGELOG_STATUS:
            problems.error(
                f"{label}: invalid changelogStatus {package.get('changelogStatus')!r}"
            )

        if package.get("filesStatus") == "unavailable":
            problems.warn(f"{label}: file list unavailable (the .deb could not be read)")
        if package.get("changelogStatus") in {"missing", "unavailable"}:
            problems.warn(f"{label}: changelog unavailable")

        # Cross-check the detail document against the summary.
        detail_path = data_root / "details" / package.get("source", "") / f"{name}.json"
        if not detail_path.is_file():
            problems.error(f"{label}: detail document missing at {detail_path}")
            continue

        try:
            detail = json.loads(detail_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            problems.error(f"{label}: detail document is not valid JSON: {error}")
            continue

        if detail.get("name") != name:
            problems.error(f"{label}: detail document belongs to {detail.get('name')!r}")
        if detail.get("version") != package.get("version"):
            problems.error(
                f"{label}: detail version {detail.get('version')!r} does not match "
                f"summary version {package.get('version')!r}"
            )
        if len(detail.get("files", [])) != package.get("filesCount", -1):
            problems.error(
                f"{label}: filesCount {package.get('filesCount')} does not match "
                f"{len(detail.get('files', []))} entries in the detail document"
            )

        for entry in detail.get("files", []):
            path = entry.get("path", "")
            if not path.startswith("/"):
                problems.error(f"{label}: file path {path!r} is not absolute")
                break

    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate collected package data")
    parser.add_argument("data", nargs="?", default="data", type=Path)
    args = parser.parse_args(argv)
    return validate(args.data).report()


if __name__ == "__main__":
    raise SystemExit(main())
