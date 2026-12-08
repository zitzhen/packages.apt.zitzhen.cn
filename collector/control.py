"""Parse Debian ``Packages`` index files and ``Release`` metadata.

The ``Packages`` format is RFC-822-ish: ``Field: value`` lines, continuation
lines that start with a space or tab, and stanzas separated by blank lines.
This module is deliberately dependency-free so it can run on any Python 3.11+
without installing anything.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# Fields whose value legitimately contains commas and which the site wants as a
# list. Order is stable so the generated JSON is deterministic.
LIST_FIELDS = (
    "Depends",
    "Pre-Depends",
    "Recommends",
    "Suggests",
    "Enhances",
    "Breaks",
    "Conflicts",
    "Replaces",
    "Provides",
)

# Fields we read from a stanza. Anything else in the index is ignored rather
# than dumped into the JSON, which keeps the output small and the schema stable.
SCALAR_FIELDS = (
    "Package",
    "Version",
    "Architecture",
    "Maintainer",
    "Section",
    "Priority",
    "Homepage",
    "Source",
    "Multi-Arch",
    "Installed-Size",
    "Filename",
    "Size",
    "MD5sum",
    "SHA1",
    "SHA256",
    "Essential",
    "Description",
)


def parse_stanzas(text: str) -> list[dict[str, str]]:
    """Split a control-format document into stanzas of field → raw value.

    Multi-line fields are joined with ``\\n`` so callers can decide how to
    present them; the continuation leading whitespace is stripped per line,
    matching how ``apt`` treats the format.
    """
    stanzas: list[dict[str, str]] = []
    current: dict[str, str] = {}
    last_field: str | None = None

    for raw_line in text.splitlines():
        if not raw_line.strip():
            if current:
                stanzas.append(current)
                current = {}
                last_field = None
            continue

        if raw_line[0] in " \t":
            if last_field is None:
                # A continuation with no field to continue: malformed, skip it
                # rather than inventing a field.
                continue
            current[last_field] = f"{current[last_field]}\n{raw_line.strip()}"
            continue

        name, sep, value = raw_line.partition(":")
        if not sep:
            continue
        name = name.strip()
        current[name] = value.strip()
        last_field = name

    if current:
        stanzas.append(current)

    return stanzas


def split_list(value: str) -> list[str]:
    """Split a comma-separated relation field into its alternatives."""
    if not value:
        return []
    return [part.strip() for part in value.split(",") if part.strip()]


def split_alternatives(entry: str) -> list[str]:
    """Split one relation entry on ``|`` (``a | b`` means either satisfies)."""
    return [part.strip() for part in entry.split("|") if part.strip()]


def relation_package_name(entry: str) -> str | None:
    """Extract the package name from a relation entry.

    ``libc6 (>= 2.34)`` → ``libc6``；``libqt5gui5t64 (>= 5.2.0)`` → the name；
    architecture qualifiers such as ``foo:any`` are reduced to ``foo``.
    """
    entry = entry.strip()
    if not entry:
        return None
    # Drop a version constraint.
    name = entry.split("(", 1)[0].strip()
    # Drop a multi-arch qualifier and a trailing comment.
    name = name.split(":", 1)[0].strip()
    name = name.split("[", 1)[0].strip()
    name = name.split("<", 1)[0].strip()
    return name or None


@dataclass
class PackageEntry:
    """One binary package from the index, normalised for the site."""

    name: str
    version: str
    architecture: str
    maintainer: str = ""
    section: str = ""
    priority: str = ""
    homepage: str | None = None
    source_package: str | None = None
    multi_arch: str | None = None
    installed_size_kb: int = 0
    deb_bytes: int = 0
    filename: str = ""
    sha256: str = ""
    md5: str = ""
    sha1: str = ""
    essential: bool = False
    short_description: str = ""
    long_description: str = ""
    relations: dict[str, list[str]] = field(default_factory=dict)

    @property
    def alternatives(self) -> dict[str, list[list[str]]]:
        """Relation field → list of alternative groups.

        ``Depends: a, b | c`` becomes
        ``{"Depends": [["a"], ["b", "c"]]}`` so the UI can render either/or.
        """
        return {
            key: [split_alternatives(entry) for entry in entries]
            for key, entries in self.relations.items()
        }

    @property
    def dependency_names(self) -> list[str]:
        """Every package name mentioned in a hard dependency field."""
        names: list[str] = []
        for key in ("Depends", "Pre-Depends", "Recommends"):
            for entry in self.relations.get(key, []):
                for alternative in split_alternatives(entry):
                    name = relation_package_name(alternative)
                    if name and name not in names:
                        names.append(name)
        return names


def _parse_description(value: str) -> tuple[str, str]:
    """Split a ``Description`` field into ``(synopsis, body)``.

    The first line is the synopsis; continuation lines form the body, where a
    lone ``.`` marks a paragraph break (Debian convention).
    """
    if not value:
        return "", ""
    lines = value.split("\n")
    synopsis = lines[0].strip()
    body_lines = []
    for line in lines[1:]:
        stripped = line.strip()
        if stripped == ".":
            # A lone "." is the Debian convention for a paragraph break.
            body_lines.append("")
        else:
            # Continuation lines may arrive either already stripped (from
            # parse_stanzas) or raw with their leading whitespace intact (when a
            # caller builds a stanza by hand). Normalise both to no indentation;
            # the description is presented as plain text, not as a diff.
            body_lines.append(stripped)
    body = "\n".join(body_lines)
    return synopsis, body.strip("\n")


def build_entry(stanza: dict[str, str]) -> PackageEntry:
    """Turn a parsed stanza into a :class:`PackageEntry`.

    Missing fields are tolerated: the live index does not populate every field
    for every package (``Homepage`` is absent for one of six, ``Source`` for
    five of six), so the site must degrade rather than fail.
    """
    synopsis, body = _parse_description(stanza.get("Description", ""))

    relations = {}
    for key in LIST_FIELDS:
        if key in stanza:
            relations[key] = split_list(stanza[key])

    def as_int(name: str) -> int:
        value = stanza.get(name, "").strip()
        try:
            return int(value) if value else 0
        except ValueError:
            return 0

    essential_raw = stanza.get("Essential", "").strip().lower()

    return PackageEntry(
        name=stanza.get("Package", "").strip(),
        version=stanza.get("Version", "").strip(),
        architecture=stanza.get("Architecture", "").strip(),
        maintainer=stanza.get("Maintainer", "").strip(),
        section=stanza.get("Section", "").strip(),
        priority=stanza.get("Priority", "").strip(),
        homepage=stanza.get("Homepage") or None,
        source_package=stanza.get("Source") or None,
        multi_arch=stanza.get("Multi-Arch") or None,
        installed_size_kb=as_int("Installed-Size"),
        deb_bytes=as_int("Size"),
        filename=stanza.get("Filename", "").strip(),
        sha256=stanza.get("SHA256", "").strip(),
        md5=stanza.get("MD5sum", "").strip(),
        sha1=stanza.get("SHA1", "").strip(),
        essential=essential_raw in {"yes", "true", "1"},
        short_description=synopsis,
        long_description=body,
        relations=relations,
    )


@dataclass
class ReleaseInfo:
    """The subset of ``Release`` the site displays and validates."""

    origin: str = ""
    label: str = ""
    suite: str = ""
    codename: str = ""
    version: str = ""
    date: str = ""
    architectures: list[str] = field(default_factory=list)
    components: list[str] = field(default_factory=list)
    description: str = ""

    @classmethod
    def from_text(cls, text: str) -> "ReleaseInfo":
        stanzas = parse_stanzas(text)
        if not stanzas:
            raise ValueError("empty Release file")
        stanza = stanzas[0]

        def words(name: str) -> list[str]:
            return [w.strip() for w in stanza.get(name, "").split() if w.strip()]

        return cls(
            origin=stanza.get("Origin", ""),
            label=stanza.get("Label", ""),
            suite=stanza.get("Suite", ""),
            codename=stanza.get("Codename", ""),
            version=stanza.get("Version", ""),
            date=stanza.get("Date", ""),
            architectures=words("Architectures"),
            components=words("Components"),
            description=stanza.get("Description", ""),
        )
