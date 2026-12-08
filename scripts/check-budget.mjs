#!/usr/bin/env node
/**
 * Enforce the performance budget on the built site.
 *
 * The budget encodes the promise this site makes: information-heavy pages that
 * do not ship a JavaScript framework to read a table. It fails the build rather
 * than printing a warning, because a budget that only warns is not a budget.
 */
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, relative } from 'node:path';

const DIST = 'dist';

/** Pages that must not load any JavaScript. */
const JS_FREE = [/^stable\/[^/]+\/index\.html$/, /^stable\/index\.html$/, /^browse\//, /^about\//, /^install\//];

/** Pages allowed to load scripts (search, and detail pages with a copy button). */
const BUDGET = {
  /** Hard ceiling for a single page, uncompressed bytes. */
  pageBytes: 120 * 1024,
  /** Total size of the built site. */
  totalBytes: 30 * 1024 * 1024,
};

function walk(dir) {
  const out = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) out.push(...walk(path));
    else out.push(path);
  }
  return out;
}

const files = walk(DIST);
const htmlFiles = files.filter((f) => f.endsWith('.html'));

const failures = [];

// --- per-page size -----------------------------------------------------------
for (const file of htmlFiles) {
  const size = statSync(file).size;
  if (size > BUDGET.pageBytes) {
    failures.push(
      `${relative(DIST, file)} is ${(size / 1024).toFixed(1)} KB, over the ` +
        `${BUDGET.pageBytes / 1024} KB page budget`,
    );
  }
}

// --- zero JavaScript on informational pages ----------------------------------
for (const file of htmlFiles) {
  const rel = relative(DIST, file);
  if (!JS_FREE.some((pattern) => pattern.test(rel))) continue;

  const html = readFileSync(file, 'utf8');
  const scriptSrc = [...html.matchAll(/<script[^>]+src="[^"]+"/g)].map((m) => m[0]);
  // The search page is exempt because searching needs an index; listing and
  // detail pages must not need one.
  if (scriptSrc.length > 0) {
    failures.push(`${rel} loads ${scriptSrc.length} script(s) but should be static`);
  }
}

// --- total size --------------------------------------------------------------
const totalBytes = files.reduce((sum, file) => sum + statSync(file).size, 0);
if (totalBytes > BUDGET.totalBytes) {
  failures.push(
    `site is ${(totalBytes / 1024 / 1024).toFixed(1)} MB, over the ` +
      `${BUDGET.totalBytes / 1024 / 1024} MB budget`,
  );
}

// --- the .deb files must never be copied into the site -----------------------
const strayDeb = files.filter((f) => f.endsWith('.deb'));
if (strayDeb.length > 0) {
  failures.push(
    `${strayDeb.length} .deb file(s) were copied into the site; packages are ` +
      `linked from the repository, not duplicated here`,
  );
}

if (failures.length > 0) {
  console.error('Budget check failed:');
  for (const failure of failures) console.error(`  - ${failure}`);
  process.exit(1);
}

console.log(
  `Budget check passed: ${htmlFiles.length} pages, ` +
    `${(totalBytes / 1024 / 1024).toFixed(2)} MB total, ` +
    `largest page ${Math.max(...htmlFiles.map((f) => statSync(f).size)) / 1024} KB`,
);
