import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

export const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
export const CHROME = process.env.CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe';
export const nameMap = () => JSON.parse(fs.readFileSync(path.join(ROOT, 'reference/name-map.json'), 'utf8'));
export const readJSON = (f) => JSON.parse(fs.readFileSync(f, 'utf8'));

// Page text in reading order, with end-of-line hyphenation joined ("busi-" + "ness" → "business").
export function pageText(lines) {
  let s = '', prev = null;
  for (const l of lines) {
    if (/[A-Za-z][-‐‑]$/.test(s) && /^[a-z]/.test(l.text)) s = s + l.text;   // U+2011: Cavell 2026-12-07 // keep the hyphen: "pre-" + "inserted" → "pre-inserted"
    else if (/^\s*[®™©℠]\s*$/.test(l.text)) s += l.text.trim(); // a superscript mark is its own line: "Kubernetes" + "®" → "Kubernetes®" (ushering p3 2026-12-07)
    // ...also typed as small letters (seamless-cx p8 2026-12-09: "IZO" + 6 pt "TM" -> "IZOTM", as automap's row reads it)
    else if (/^\s*(TM|SM)\s*$/.test(l.text) && /\w$/.test(s) && prev && l.size && l.size < 0.8 * prev.size) s += l.text.trim();
    else s += (s ? ' ' : '') + l.text;
    prev = l;
  }
  // a drawn soft hyphen inside a word is a visible hyphen (safepass p1 2026-12-14: Trebuchet's re-set "well-being" reads
  // back as U+00AD and the check saw "wellbeing")
  return s.replace(/\s+/g, ' ').replace(/(\w)­(?=\w)/g, '$1-').trim();
}

// Parse the Change Control Manifest table from approved-change-map.md.
// Columns: ID | Page | Line | Original | Proposed | Type | Reason | Source | Status
export function readChangeMap(file) {
  const md = fs.readFileSync(file, 'utf8');
  const start = md.indexOf('## Change Control Manifest');
  if (start < 0) throw new Error('approved-change-map.md has no "## Change Control Manifest" section');
  const rows = [];
  for (const line of md.slice(start).split('\n')) {
    if (!/^\|\s*[A-Z]+-\d+/.test(line)) continue;
    const c = line.split(/(?<!\\)\|/).slice(1, -1).map((x) => x.trim().replace(/\\\|/g, '|').replace(/^`|`$/g, ''));
    if (c.length < 9) continue;
    if (!c[3] && !c[8]) continue; // empty template stub
    rows.push({ id: c[0], page: +c[1], line: c[2], original: c[3], proposed: c[4], type: c[5], reason: c[6], source: c[7], status: c[8] });
  }
  return rows;
}

export const countOf = (hay, needle) => {
  if (!needle) return 0; let n = 0, i = 0;
  while ((i = hay.indexOf(needle, i)) !== -1) { n++; i += needle.length; }
  return n;
};

export function multisetDiff(a, b) {
  const m = new Map();
  a.forEach((w) => m.set(w, (m.get(w) || 0) + 1));
  b.forEach((w) => m.set(w, (m.get(w) || 0) - 1));
  const missing = [], extra = [];
  for (const [w, n] of m) { if (n > 0) missing.push(n > 1 ? `${w} ×${n}` : w); if (n < 0) extra.push(-n > 1 ? `${w} ×${-n}` : w); }
  return { missing, extra };
}

// Word-level LCS diff → list of hunks with context (for readable reports)
export function seqDiff(a, b, ctx = 4) {
  const n = a.length, m = b.length;
  if (n * m > 4e6) return [{ note: 'too long for sequence diff; multiset diff only' }];
  const dp = Array.from({ length: n + 1 }, () => new Uint16Array(m + 1));
  for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) dp[i][j] = a[i] === b[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
  const ops = []; let i = 0, j = 0;
  while (i < n && j < m) { if (a[i] === b[j]) { ops.push(['=', a[i]]); i++; j++; } else if (dp[i + 1][j] >= dp[i][j + 1]) ops.push(['-', a[i++]]); else ops.push(['+', b[j++]]); }
  while (i < n) ops.push(['-', a[i++]]); while (j < m) ops.push(['+', b[j++]]);
  const hunks = []; let k = 0;
  while (k < ops.length) {
    if (ops[k][0] === '=') { k++; continue; }
    let e = k; while (e < ops.length && ops[e][0] !== '=') e++;
    const before = ops.slice(Math.max(0, k - ctx), k).map((o) => o[1]).join(' ');
    const after = ops.slice(e, e + ctx).map((o) => o[1]).join(' ');
    hunks.push({ before, removed: ops.slice(k, e).filter((o) => o[0] === '-').map((o) => o[1]).join(' '), added: ops.slice(k, e).filter((o) => o[0] === '+').map((o) => o[1]).join(' '), after });
    k = e;
  }
  return hunks;
}

export const mdEsc = (s) => String(s ?? '').replace(/\|/g, '\\|').replace(/\n/g, ' ');

// --pages "2,3" or "2-4,6" → Set of page numbers (null when the option is absent). Used for targeted rechecks.
export function parsePages(argv) {
  const i = argv.indexOf('--pages'); if (i < 0) return null;
  const set = new Set();
  for (const part of String(argv[i + 1] || '').split(',')) { const m = part.trim().match(/^(\d+)(?:-(\d+))?$/); if (!m) continue; for (let p = +m[1]; p <= +(m[2] || m[1]); p++) set.add(p); }
  if (!set.size) { console.error('--pages needs a list such as 2,3 or 2-4'); process.exit(1); }
  return set;
}
