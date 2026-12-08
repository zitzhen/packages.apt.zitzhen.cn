"""Read package metadata back out of a ``.deb`` using ``dpkg-deb``.

The site shows a file list and a changelog for every package, and neither is
available in the ``Packages`` index (the repository publishes no
``Contents-amd64``). They have to be read from the archive itself.

Every modern package here is compressed with zstd (``data.tar.zst``), so a
pure-Python unpacker would need an extra dependency. ``dpkg-deb`` is already
present on any Debian/Ubuntu host -- and on the GitHub Actions runner -- so it
is used instead, with ``--fsys-tarfile`` streaming into ``tar`` so the archive
is never fully extracted to disk.
"""

from __future__ import annotations

import gzip
import io
import re
import shutil
import subprocess
import tarfile
from dataclasses import dataclass

# ``dpkg-deb -c`` prints one line per entry:
#   drwxr-xr-x root/root         0 2026-08-17 20:00 ./
#   -rw-r--r-- root/root       123 2026-08-17 20:00 ./usr/share/doc/x/y
#   lrwxrwxrwx root/root         0 2026-08-17 20:00 ./usr/lib/a -> ../../../b
_LISTING_RE = re.compile(
    r"^(?P<mode>[-dlcbps][rwxSsTt-]{9})\s+"
    r"(?P<owner>\S+)\s+"
    r"(?P<size>\d+)\s+"
    r"(?P<date>\d{4}-\d{2}-\d{2})\s+"
    r"(?P<time>\d{2}:\d{2})\s+"
    r"(?P<path>.+?)"
    r"(?:\s+->\s+(?P<target>.+))?$"
)

# Changelog locations, in preference order. Debian policy puts the binary
# package's own changelog first; ``changelog.gz`` is the upstream one.
CHANGELOG_CANDIDATES = (
    "usr/share/doc/{name}/changelog.Debian.gz",
    "usr/share/doc/{name}/changelog.gz",
    "usr/share/doc/{name}/changelog.Debian",
    "usr/share/doc/{name}/changelog",
)

# Guards so a pathological package cannot bloat the site or stall the build.
MAX_CHANGELOG_BYTES = 256 * 1024
MAX_CHANGELOG_LINES = 2000
MAX_FILES = 20000


class DpkgMissingError(RuntimeError):
    """Raised when ``dpkg-deb`` is not installed."""


@dataclass
class DebFile:
    path: str
    mode: str
    size: int
    link_target: str | None

    @property
    def is_dir(self) -> bool:
        return self.mode.startswith("d")

    @property
    def is_link(self) -> bool:
        return self.mode.startswith("l")


def ensure_tools() -> None:
    """Fail fast with an actionable message when ``dpkg-deb`` is unavailable."""
    if shutil.which("dpkg-deb") is None:
        raise DpkgMissingError(
            "dpkg-deb not found. It ships with dpkg, which is present on Debian, "
            "Ubuntu, and GitHub Actions ubuntu-latest runners. Install dpkg to "
            "run the collector."
        )


def list_files(deb_path: str) -> list[DebFile]:
    """Return the archive contents, or an empty list if it cannot be read."""
    result = subprocess.run(
        ["dpkg-deb", "-c", deb_path],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return []

    entries: list[DebFile] = []
    for line in result.stdout.splitlines():
        match = _LISTING_RE.match(line)
        if match is None:
            continue
        path = match.group("path").strip()
        if path in {"./", "."}:
            continue
        entries.append(
            DebFile(
                path=_normalise_path(path),
                mode=match.group("mode"),
                size=int(match.group("size")),
                link_target=match.group("target"),
            )
        )
        if len(entries) >= MAX_FILES:
            break
    return entries


def _normalise_path(path: str) -> str:
    """Turn ``./usr/bin/foo`` into ``/usr/bin/foo``.

    Directory entries in ``dpkg-deb -c`` output end with a slash; it is removed
    so a directory and the file it contains share the same key space, which is
    what the tree view and the tests both expect.
    """
    if path.startswith("./"):
        path = path[1:]
    if not path.startswith("/"):
        path = "/" + path
    if len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/")
    return path or "/"


def control_field(deb_path: str, field_name: str) -> str:
    """Read one field from a package's control file."""
    result = subprocess.run(
        ["dpkg-deb", "-f", deb_path, field_name],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return ""
    return result.stdout.strip()


def control_fields(deb_path: str) -> dict[str, str]:
    """Read the whole control stanza as a dict."""
    result = subprocess.run(
        ["dpkg-deb", "-f", deb_path],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return {}
    fields: dict[str, str] = {}
    last: str | None = None
    for line in result.stdout.splitlines():
        if not line.strip():
            continue
        if line[0] in " \t" and last:
            fields[last] += "\n" + line.strip()
            continue
        name, sep, value = line.partition(":")
        if not sep:
            continue
        last = name.strip()
        fields[last] = value.strip()
    return fields


def read_member(deb_path: str, member: str) -> bytes | None:
    """Stream one file out of the package's ``data`` archive.

    Uses ``dpkg-deb --fsys-tarfile`` piped into :mod:`tarfile`, so nothing is
    written to disk and the archive is not extracted in full.
    """
    process = subprocess.Popen(
        ["dpkg-deb", "--fsys-tarfile", deb_path],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    try:
        if process.stdout is None:
            return None
        with tarfile.open(fileobj=process.stdout, mode="r|") as archive:
            wanted = member.lstrip("./")
            for info in archive:
                if info.name.lstrip("./") == wanted:
                    if not info.isfile():
                        return None
                    handle = archive.extractfile(info)
                    if handle is None:
                        return None
                    return handle.read(MAX_CHANGELOG_BYTES + 1)
            return None
    except (tarfile.TarError, OSError):
        return None
    finally:
        process.stdout and process.stdout.close()
        process.kill()
        process.wait()


def _decode(data: bytes) -> str:
    """Decode changelog bytes, tolerating whatever charset the packager used."""
    if data.startswith(b"\x1f\x8b"):
        try:
            data = gzip.decompress(data)
        except OSError:
            return ""
    return data.decode("utf-8", errors="replace")


@dataclass
class Changelog:
    path: str | None
    text: str
    truncated: bool
    status: str  # "ok" | "missing" | "truncated"


def read_changelog(deb_path: str, package_name: str) -> Changelog:
    """Find and read the package's changelog."""
    for template in CHANGELOG_CANDIDATES:
        member = template.format(name=package_name)
        raw = read_member(deb_path, member)
        if raw is None:
            continue

        text = _decode(raw)
        if not text.strip():
            continue

        truncated = False
        if len(raw) > MAX_CHANGELOG_BYTES:
            truncated = True
        lines = text.splitlines()
        if len(lines) > MAX_CHANGELOG_LINES:
            text = "\n".join(lines[:MAX_CHANGELOG_LINES])
            truncated = True

        return Changelog(
            path=member,
            text=text,
            truncated=truncated,
            status="truncated" if truncated else "ok",
        )

    return Changelog(path=None, text="", truncated=False, status="missing")


def is_readable(deb_path: str) -> bool:
    """Cheap validity check used before spending time on extraction."""
    result = subprocess.run(
        ["dpkg-deb", "-I", deb_path],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.returncode == 0
