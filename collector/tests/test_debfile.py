"""Reading .deb contents.

These tests need ``dpkg-deb``; they build a tiny package on the fly so they do
not depend on the network or on a pre-downloaded fixture.
"""

from __future__ import annotations

import shutil
import subprocess

import pytest

from debfile import (
    CHANGELOG_CANDIDATES,
    DpkgMissingError,
    _LISTING_RE,
    _normalise_path,
    ensure_tools,
    is_readable,
    list_files,
    read_changelog,
)

requires_dpkg = pytest.mark.skipif(
    shutil.which("dpkg-deb") is None or shutil.which("dpkg") is None,
    reason="dpkg-deb is not installed",
)


@requires_dpkg
def test_ensure_tools_passes_when_dpkg_exists() -> None:
    ensure_tools()  # must not raise


def test_ensure_tools_message_is_actionable(monkeypatch) -> None:
    monkeypatch.setattr("debfile.shutil.which", lambda _: None)
    with pytest.raises(DpkgMissingError) as error:
        ensure_tools()
    message = str(error.value)
    assert "dpkg-deb" in message
    assert "dpkg" in message


def test_listing_regex_matches_a_regular_file() -> None:
    line = "-rw-r--r-- root/root       123 2026-08-17 20:00 ./usr/share/doc/x/y"
    match = _LISTING_RE.match(line)
    assert match is not None
    assert match.group("mode") == "-rw-r--r--"
    assert match.group("size") == "123"
    assert match.group("path") == "./usr/share/doc/x/y"
    assert match.group("target") is None


def test_listing_regex_matches_a_symlink() -> None:
    line = "lrwxrwxrwx root/root         0 2026-08-17 20:00 ./usr/lib/a -> ../../../b"
    match = _LISTING_RE.match(line)
    assert match is not None
    assert match.group("target") == "../../../b"


def test_listing_regex_matches_a_directory() -> None:
    line = "drwxr-xr-x root/root         0 2026-08-17 20:00 ./usr/"
    match = _LISTING_RE.match(line)
    assert match is not None
    assert match.group("mode").startswith("d")


def test_listing_regex_handles_a_path_containing_spaces() -> None:
    line = "-rw-r--r-- root/root        12 2026-08-17 20:00 ./usr/share/a b/c.txt"
    match = _LISTING_RE.match(line)
    assert match is not None
    assert match.group("path") == "./usr/share/a b/c.txt"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("./usr/bin/x", "/usr/bin/x"),
        ("usr/bin/x", "/usr/bin/x"),
        ("/usr/bin/x", "/usr/bin/x"),
        ("./", "/"),
        ("./usr/bin/", "/usr/bin"),
        ("/usr/lib/foo/", "/usr/lib/foo"),
    ],
)
def test_normalise_path(raw: str, expected: str) -> None:
    assert _normalise_path(raw) == expected


def test_changelog_candidates_prefer_the_debian_changelog() -> None:
    first = CHANGELOG_CANDIDATES[0].format(name="pkg")
    assert first == "usr/share/doc/pkg/changelog.Debian.gz"
    # The gzipped Debian changelog must be tried before the plain upstream one.
    assert CHANGELOG_CANDIDATES.index(
        "usr/share/doc/{name}/changelog.Debian.gz"
    ) < CHANGELOG_CANDIDATES.index("usr/share/doc/{name}/changelog.gz")


@pytest.fixture
def built_deb(tmp_path):
    """Build a minimal but valid .deb so extraction is tested for real."""
    root = tmp_path / "pkg"
    (root / "DEBIAN").mkdir(parents=True)
    (root / "usr" / "bin").mkdir(parents=True)
    (root / "usr" / "share" / "doc" / "demo").mkdir(parents=True)

    (root / "DEBIAN" / "control").write_text(
        "Package: demo\n"
        "Version: 1.2.3-1\n"
        "Architecture: amd64\n"
        "Maintainer: Test <test@example.com>\n"
        "Section: utils\n"
        "Description: a demo package\n"
        " Long description line.\n",
        encoding="utf-8",
    )
    (root / "usr" / "bin" / "demo").write_text("#!/bin/sh\necho hi\n", encoding="utf-8")
    (root / "usr" / "bin" / "demo").chmod(0o755)
    (root / "usr" / "share" / "doc" / "demo" / "changelog.Debian.gz").write_bytes(
        subprocess.run(
            ["gzip", "-9c"],
            input=b"demo (1.2.3-1) unstable; urgency=medium\n\n  * Initial release.\n",
            capture_output=True,
            check=True,
        ).stdout
    )
    (root / "usr" / "lib").mkdir()
    (root / "usr" / "lib" / "demo-link").symlink_to("/usr/bin/demo")

    out_dir = tmp_path / "out"
    out_dir.mkdir()
    subprocess.run(
        ["dpkg-deb", "--build", "--root-owner-group", str(root), str(out_dir / "demo.deb")],
        check=True,
        capture_output=True,
    )
    return out_dir / "demo.deb"


@requires_dpkg
def test_reads_the_file_list_of_a_real_package(built_deb) -> None:
    assert is_readable(str(built_deb))
    entries = list_files(str(built_deb))
    paths = {entry.path for entry in entries}

    assert "/usr/bin/demo" in paths
    assert "/usr/bin" in paths

    binary = next(entry for entry in entries if entry.path == "/usr/bin/demo")
    assert binary.mode.startswith("-")
    assert binary.size > 0
    assert binary.is_dir is False

    directory = next(entry for entry in entries if entry.path == "/usr/bin")
    assert directory.is_dir is True


@requires_dpkg
def test_reads_a_symlink_target(built_deb) -> None:
    entries = list_files(str(built_deb))
    link = next((entry for entry in entries if entry.path == "/usr/lib/demo-link"), None)
    assert link is not None, "symlink was not listed"
    assert link.is_link is True
    assert link.link_target == "/usr/bin/demo"


@requires_dpkg
def test_reads_the_changelog_from_a_real_package(built_deb) -> None:
    changelog = read_changelog(str(built_deb), "demo")
    assert changelog.status == "ok"
    assert changelog.path == "usr/share/doc/demo/changelog.Debian.gz"
    assert "Initial release" in changelog.text
    assert changelog.truncated is False


@requires_dpkg
def test_missing_changelog_is_reported_not_raised(built_deb) -> None:
    changelog = read_changelog(str(built_deb), "this-package-has-no-doc-dir")
    assert changelog.status == "missing"
    assert changelog.path is None
    assert changelog.text == ""


@requires_dpkg
def test_unreadable_archive_degrades_quietly(tmp_path) -> None:
    broken = tmp_path / "broken.deb"
    broken.write_bytes(b"this is not a deb")
    assert is_readable(str(broken)) is False
    assert list_files(str(broken)) == []
    assert read_changelog(str(broken), "x").status == "missing"
