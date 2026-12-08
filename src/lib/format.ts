/**
 * Display helpers.
 *
 * Package listings mix kilobyte `Installed-Size` values with byte-exact `Size`
 * values, and a repository's `Release` date uses RFC 2822. Both need presenting
 * consistently without pulling in a formatting library.
 */

/** Format a byte count the way a package manager would (`1.2 MB`, `209 KB`). */
export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) return '—';
  if (bytes === 0) return '0 B';
  if (bytes < 1024) return `${bytes} B`;

  const units = ['KB', 'MB', 'GB', 'TB'];
  let value = bytes / 1024;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }

  // One decimal keeps a table column narrow while staying meaningful: the
  // difference between 209 KB and 210 KB does not matter to a reader.
  const rounded = value >= 100 ? Math.round(value) : Math.round(value * 10) / 10;
  return `${rounded} ${units[unit]}`;
}

/** Format Debian's `Installed-Size`, which is in kilobytes. */
export function formatInstalledSize(kilobytes: number): string {
  if (!Number.isFinite(kilobytes) || kilobytes <= 0) return '—';
  return formatBytes(kilobytes * 1024);
}

/**
 * Format a `Release` date (`Thu, 03 Dec 2026 13:41:50 +0000`).
 *
 * Falls back to the raw string: the date is metadata, not a computation, and a
 * malformed one should still be visible rather than silently dropped.
 */
export function formatReleaseDate(value: string): string {
  if (!value) return '—';
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;

  return new Intl.DateTimeFormat('en-GB', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    timeZone: 'UTC',
    timeZoneName: 'short',
  }).format(parsed);
}

/** Format the collector's ISO timestamp (`2026-12-08T14:14:13Z`). */
export function formatGeneratedAt(value: string): string {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return new Intl.DateTimeFormat('en-GB', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    timeZone: 'UTC',
    timeZoneName: 'short',
  }).format(parsed);
}

/** Short commit hash for display, with the full value kept in `title`. */
export function shortCommit(commit: string | null): string {
  if (!commit) return '—';
  return commit.slice(0, 10);
}

/**
 * Split a relation entry into its name and constraint.
 *
 * `libc6 (>= 2.39)` becomes `{ name: 'libc6', constraint: '>= 2.39' }`, so the
 * UI can style the name as a link and keep the constraint as plain text.
 */
export function splitRelation(entry: string): { name: string; constraint: string } {
  const index = entry.indexOf('(');
  if (index === -1) return { name: entry.trim(), constraint: '' };

  const name = entry.slice(0, index).trim();
  const constraint = entry.slice(index).trim().replace(/^\(|\)$/g, '');
  return { name, constraint };
}

/** Split an `a | b` alternative group into its members. */
export function splitAlternatives(entry: string): string[] {
  return entry
    .split('|')
    .map((part) => part.trim())
    .filter(Boolean);
}

/** A package's base name for a relation entry, ignoring `:arch` qualifiers. */
export function relationName(entry: string): string {
  return splitRelation(entry).name.split(':')[0].trim();
}

/** Turn a changelog into display lines, preserving blank lines. */
export function changelogLines(text: string): string[] {
  return text.split('\n');
}

/** Truncate a URL for display without losing the start that identifies it. */
export function shortenUrl(url: string, max = 64): string {
  if (url.length <= max) return url;
  return `${url.slice(0, max - 1)}…`;
}

/** Pluralise a count. */
export function plural(count: number, singular: string, pluralForm?: string): string {
  return count === 1 ? singular : (pluralForm ?? `${singular}s`);
}
