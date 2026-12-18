#!/usr/bin/env node
// Content integrity: SOURCE + approved change map → EXPECTED text, then diff it against the OUTPUT PDF and the HTML.
// Anything that differs and is not explained by an Approved change-map row is reported as UNINTENDED.
// Usage: node tools/compare.mjs <source extract.json> <output extract.json> <approved-change-map.md> <out.md> [--html layout.json] [--pages 2,3]
// --pages: partial recheck. Every check still runs; the report keeps only findings on those pages plus document-level ones (page 0).
import fs from 'node:fs';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { readJSON, readChangeMap, pageText, countOf, multisetDiff, seqDiff, nameMap, mdEsc, parsePages } from './lib/common.mjs';
import { words, numbers } from './lib/pdf.mjs';
// generic labels the user keeps (auto-rules type KEEP): never an "old product name left"
const AUTO = JSON.parse(fs.readFileSync(new URL('../rules/auto-rules.json', import.meta.url), 'utf8'));
const KEEP = AUTO.rules.filter((r) => r.type === 'KEEP').map((r) => new RegExp(r.find, 'gi'));

const a = process.argv.slice(2);
const [srcF, outF, mapF, reportF] = a; const htmlI = a.indexOf('--html');
if (!reportF) { console.error('Usage: compare.mjs <src extract.json> <out extract.json> <change-map.md> <out.md> [--html layout.json]'); process.exit(1); }
const S = readJSON(srcF), O = readJSON(outF), rows = readChangeMap(mapF), nm = nameMap();
// the user's own names (auto-rules "names", e.g. Kaleyra -> Customer Experience Platform) are client names too
for (const x of AUTO.names || []) if (x.client_sheet !== false && !nm.approvedNames.some((n) => n.name === x.new)) nm.approvedNames.push({ name: x.new, refs: [x.source], ref: x.source });
// a user name that is not on the client sheet ("client_sheet": false) is expected text, never lost content, but it is asked
// every time (user 2026-12-09, "Tata Communications Video API")
const offSheet = (AUTO.names || []).filter((x) => x.client_sheet === false).map((x) => x.new);
const H = htmlI >= 0 ? readJSON(a[htmlI + 1]) : null;
const PAGES = parsePages(a);
const BTN = {};
const btn = (f) => BTN[f] ??= JSON.parse(spawnSync('python', ['-P', '-E', '-W', 'ignore', fileURLToPath(new URL('./inplace/text_edit.py', import.meta.url)), 'button-text', f], { encoding: 'utf8' }).stdout || '{}');
const R = []; const fail = (sev, check, page, detail) => R.push({ sev, check, page, detail });

// 1. Apply approved rows to the source → expected text
const approved = rows.filter((r) => /^approved$/i.test(r.status));
const notApproved = rows.filter((r) => !/^approved$/i.test(r.status));
const expected = {}; const sourceTxt = {}; const outTxt = {};
// private-use characters stand for glyphs the source gives no character for (fix_tounicode.py: list numbers, bullets kept
// as drawn): placeholders, not words, so one lost from the hidden text is not lost content (mobile-first p26 2026-12-08)
const noPua = (t) => t.replace(/[-]/g, ' ');
// a line painted again exactly over itself (same text, same place) is one line on the page (sase p2 2026-12-10: the source
// paints its text 2-3 times; an edited line re-set with another count read as missing words)
// ...or a piece of it, where the extraction split one copy (its first word read as a line of its own)
const once = (lines) => lines.filter((l, i) => !lines.some((m, j) => j !== i && Math.abs(m.x - l.x) < 1 && Math.abs(m.y - l.y) < 1
  && m.text.startsWith(l.text.trim()) && (m.text.length > l.text.trim().length || j < i)));
for (const pg of S.pages) { sourceTxt[pg.page] = noPua(pageText(once(pg.lines))); expected[pg.page] = sourceTxt[pg.page]; }
for (const pg of O.pages) outTxt[pg.page] = noPua(pageText(once(pg.lines)));
// outlined (vector) words set as live text by outline_text.py: no source text to match, the new words are expected
const outlined = (r) => /\[outlined\]/i.test(r.line);
for (const r of rows.filter((r) => (/^\((added|image text)\)$/i.test(r.original) || outlined(r)) && /^(approved|protected)$/i.test(r.status))) expected[r.page] = (expected[r.page] || '') + ' ' + r.proposed; // template additions / image text made live
for (const [ri, r] of approved.entries()) {
  if (r.original === r.proposed || /^\((added|image text)\)$/i.test(r.original) || outlined(r)) continue;
  if (/^(STYLE|DESIGN|LOGO|COLOUR|LAYOUT)/i.test(r.type)) continue; // non-text rows
  const t = expected[r.page] ?? '';
  const lig = (x) => x.replace(/[ﬀ-ﬆ]/g, (c) => c.normalize('NFKC'));   // 'oﬀerings' in a row, 'offerings' in the page text
  let orig = lig(r.original).replace(/\s+/g, ' ');
  // the source's own extraction glues words whose space is only a gap (pov p6 2026-12-10: "portal,GlobalRapide" for the
  // row ", GlobalRapide"): the row without its spaces
  if (!t.includes(orig) && !t.includes(r.original.replace(/\s+/g, ' ')) && orig.includes(' ') && t.includes(orig.replace(/ /g, ''))) orig = orig.replace(/ /g, '');
  // a trademark typed as letters is its own word in the source's extraction ("IZO TM", "MOVE TM API Library"; text_edit.py
  // reads "IZOTM"): the row with that space (digital-disruption p2 2026-12-14)
  if (!t.includes(orig) && t.includes(orig.replace(/(\w)TM\b/g, '$1 TM'))) orig = orig.replace(/(\w)TM\b/g, '$1 TM');
  // words inside a form button's appearance (interactive-ebook-bfsi p11 2026-12-11: the pop-ups' "ensuing") are in no extract:
  // the row must read in the source's button text and its new words in the output's (text_edit.py button_edit)
  if (!t.includes(orig) && (btn(S.file)[r.page] || '').includes(r.original)) {
    if (!(btn(O.file)[r.page] || '').includes(r.proposed)) fail('ERROR', 'button text not changed', r.page, `${r.id}: "${r.proposed}" not in the output's button on page ${r.page}`);
    continue;
  }
  if (!t.includes(orig) && !t.includes(r.original.replace(/\s+/g, ' '))) { fail('ERROR', 'change-map row does not match source', r.page, `${r.id}: "${r.original}" not found on page ${r.page}`); continue; }
  // the first whole-word match, as text_edit.py edits (tco p16: "license" -> "licence" is not the "license" in "licenses")
  const sub = (o, n) => {
    const w = (c) => /[\p{L}\p{N}]/u.test(c || '');
    let i = t.indexOf(o); const hits = [];
    for (let k = i; k >= 0; k = t.indexOf(o, k + 1)) if (!(w(o[0]) && w(t[k - 1])) && !(w(o.at(-1)) && w(t[k + o.length]))) hits.push(k);
    // text_edit edits a line, not the first match: with two matches the one whose new text reads on in the output wins
    // (verisure p6 2026-12-09: "Communications Kaleyra-Verisure" heading kept, "Communications Kaleyra's WhatsApp" renamed)
    const ws = (x) => x.replace(/\s+/g, ' ');
    // the words before count too (pov p6 2026-12-10: N-006 "GlobalRapide" -> "Our Managed UCaaS" took the one after "portal,",
    // where the output reads "our", and N-007 ", GlobalRapide" then found nothing): the hit that reads on at both ends wins
    const out_ = ws(outTxt[r.page] || ''), first = n.split(' ')[0];
    const score = (k) => (out_.includes(ws(n.split(' ').at(-1) + t.slice(k + o.length, k + o.length + 12))) ? 2 : 0)   // last word: a wrapped heading's lines can come out of order
      + ((first && out_.includes(ws(t.slice(Math.max(0, k - 12), k) + first))) ? 1 : 0);
    // a hit inside a later row's own words is that row's (pov p6 2026-12-10: N-006 "GlobalRapide" took the one in N-007's
    // ", GlobalRapide", which then found nothing), as text_edit.py's _pending: free hits first, all of them when none is free
    const later = approved.slice(ri + 1).filter((x) => x.page === r.page && x.original.length > o.length && x.original.replace(/\s+/g, ' ').includes(o)).map((x) => x.original.replace(/\s+/g, ' '));
    const taken = (k) => later.some((x) => { const off = x.indexOf(o); return t.slice(k - off, k - off + x.length) === x; });
    const pool = hits.some((k) => !taken(k)) ? hits.filter((k) => !taken(k)) : hits;
    if (pool.length) i = pool.reduce((b, k) => (score(k) > score(b) ? k : b), pool[0]);
    return t.slice(0, i) + n + t.slice(i + o.length);
  };
  expected[r.page] = t.includes(orig) ? sub(orig, r.proposed === '(removed)' ? '' : lig(r.proposed).replace(/\s+/g, ' '))
    : sub(r.original.replace(/\s+/g, ' '), r.proposed === '(removed)' ? '' : r.proposed.replace(/\s+/g, ' '));
}

// 1b. Text at the page edge. The client portal reports text whose box touches or leaves the page as a MAJOR
// "Text appears to run off the edge of the page" (its detector is not in automated checks/, so approximate it:
// any output line within 2 pt of an edge, even if hidden behind an image). Found 2026-11-27 on the "Internal" label.
for (const op of O.pages) for (const l of op.lines) {
  const x1 = l.x + l.w, top = l.y - l.size, bot = l.y + l.size * 0.3;
  // rotated text runs along y, so its width is not an x extent (AI-first p3 2026-12-07: vertical "VALUE CREATION")
  // glyphs stand on the side their tops point to: upward text spans x-size..x+0.3size (Genesys EUROPE p1 2026-12-09:
  // x+size put a brush-script word 28 pt inside the page "at the edge")
  // the same text at about the same place in the source: a print slug kept as drawn (e-book p13/p14 2026-12-09 "B0BC25"):
  // the portal gate (portal.mjs) did not report it, so a remark. Rotated too (us-guide-to-mms 2026-12-10: decorative "C"
  // past the bottom edge in the source; the font swap moves it a few pt, hence 10 pt on both axes)
  const srcPg = S.pages.find((p) => p.page === op.page);
  const bin = (t) => /^[01\s]+$/.test(t);   // a binary-digit texture kept as drawn, grouped into lines differently (mitre p1 2026-12-11)
  const asSrc = srcPg && srcPg.lines.some((s) => Math.abs(s.y - l.y) < (l.rot ? 10 : 2) && (Math.abs(s.x - l.x) < 10 && (s.text.includes(l.text.trim()) || l.text.includes(s.text.trim())) || bin(l.text) && bin(s.text)));
  if (l.rot) { const [rx0, rx1] = l.rot > 0 ? [l.x - l.size, l.x + l.size * 0.3] : [l.x - l.size * 0.3, l.x + l.size];
    if (rx0 < 2 || rx1 > op.widthPt - 2 || l.y < 2 || l.y > op.heightPt - 2) fail(asSrc ? 'WARN' : 'ERROR', 'text at the page edge (portal: MAJOR "Text appears to run off the edge of the page")', op.page, `rotated "${l.text.slice(0, 60)}" at x ${l.x}, y ${l.y}: move it inside the margin`); continue; }
  if (l.x < 2 || x1 > op.widthPt - 2 || top < 2 || bot > op.heightPt - 2) fail(asSrc ? 'WARN' : 'ERROR', 'text at the page edge (portal: MAJOR "Text appears to run off the edge of the page")', op.page, `"${l.text.slice(0, 60)}" x ${l.x}–${x1.toFixed(1)}, baseline y ${l.y} on a ${op.widthPt}×${op.heightPt} pt page: move it inside the margin`);
}

// 2. Structure
if (S.pageCount !== O.pageCount) fail('ERROR', 'page count', 0, `source ${S.pageCount} vs output ${O.pageCount}`);
for (const sp of S.pages) {
  const op = O.pages.find((p) => p.page === sp.page); if (!op) continue;
  if (Math.abs(sp.widthPt - op.widthPt) > 1 || Math.abs(sp.heightPt - op.heightPt) > 1) fail('ERROR', 'page size', sp.page, `source ${sp.widthPt}×${sp.heightPt} vs output ${op.widthPt}×${op.heightPt}`);
  if (sp.orientation !== op.orientation) fail('ERROR', 'orientation', sp.page, `${sp.orientation} → ${op.orientation}`);
}

// a number drawn as two touching spans ("0" + "1" in the source, "01" in the rebuild: evolving p3 2026-12-07) is the same
// number: a missing pair that joins (either order) into an extra token cancels out
function joinSplitNumbers(d0) {
  // multisetDiff writes repeats as "2 ×4": one entry per copy here, merged again at the end (video playbook p4 "2 0 2 3")
  const ex = (l) => l.flatMap((w) => { const m = w.match(/^(.*) ×(\d+)$/); return m ? Array(+m[2]).fill(m[1]) : [w]; });
  const co = (l) => [...l.reduce((m, w) => m.set(w, (m.get(w) || 0) + 1), new Map())].map(([w, n]) => (n > 1 ? `${w} ×${n}` : w));
  const d = { ...d0, missing: ex(d0.missing), extra: ex(d0.extra) };
  for (const x of [...d.extra]) {
    // ...and a name with its superscript mark ("CCaaS" + "TM" -> "CCaaSTM", winning p18 2026-12-08)
    const tm = /^\w+TM$/.test(x);
    // a letter-spaced figure reads digit by digit in the source ("2 0 2 7", "$34" + "M") and as one once re-set (video
    // playbook p4 2026-12-09): missing pieces that spell it in order (a unit letter may end it) cancel out
    if (/\d/.test(x) && !tm) {
      // trailing punctuation rides on the joined word ("2028" + "3" -> "20283,", iiot p4 2026-12-14)
      const m = d.missing, used = []; let rest = x.replace(/[,.;:]+$/, '');
      while (rest) {
        const k = m.map((w, i) => [w, i]).filter(([w, i]) => !used.includes(i) && w && rest.startsWith(w)).sort((a, b) => b[0].length - a[0].length)[0];
        if (!k) break; used.push(k[1]); rest = rest.slice(k[0].length);
      }
      if (used.length && (!rest && used.length > 1 || /^[A-Za-z%]+$/.test(rest))) { for (const i of used.sort((a, b) => b - a)) m.splice(i, 1); d.extra.splice(d.extra.indexOf(x), 1); continue; }
    }
    if (!/^\d{2,}$/.test(x) && !tm) continue;
    const m = d.missing;
    hit: for (let i = 0; i < m.length; i++) for (let j = 0; j < m.length; j++) {
      if (i !== j && (tm ? m[j] === 'TM' : /^\d+$/.test(m[i]) && /^\d+$/.test(m[j])) && m[i] + m[j] === x) {
        for (const k of [i, j].sort((a, b) => b - a)) m.splice(k, 1);
        d.extra.splice(d.extra.indexOf(x), 1); break hit;
      }
    }
  }
  // the reverse: a figure read whole in the source and in pieces once font_swap re-sets angled text glyph by glyph
  // (ciso-ddos p1 2026-12-11: "{.00}" -> "{.0" "0}"): output digit pieces that spell it in order cancel out
  for (const x of [...d.missing]) {
    if (!/^\d{2,}$/.test(x)) continue;
    const e = d.extra, used = []; let rest = x;
    while (rest) {
      const k = e.map((w, i) => [w, i]).filter(([w, i]) => !used.includes(i) && /^\d+$/.test(w) && rest.startsWith(w)).sort((a, b) => b[0].length - a[0].length)[0];
      if (!k) break; used.push(k[1]); rest = rest.slice(k[0].length);
    }
    if (!rest && used.length > 1) { for (const i of used.sort((a, b) => b - a)) e.splice(i, 1); d.missing.splice(d.missing.indexOf(x), 1); }
  }
  return { ...d, missing: co(d.missing), extra: co(d.extra) };
}

// a letter-spaced heading reads letter by letter in the source ("I N T R O D U C T I O N") and as one word once re-set
// in Trebuchet (10dlc p3 / p12 2026-12-08): the same word, so the single letters and the joined word cancel out
function joinSpacedLetters(d) {
  for (const x of [...d.extra]) {
    // short words and ' - too (holiday 2026-12-09: "IT'S", "OF", "DON'T", "Multi-Channel"); every letter must pair with a
    // missing single letter, punctuation only if it is there (the source letters drop the apostrophe)
    if (!/^[\p{L}\p{N}'’-]+$/u.test(x) || (x.match(/[\p{L}\p{N}]/gu) || []).length < 2) continue;
    const m = d.missing.flatMap((w) => { const r = /^(.+) ×(\d+)$/.exec(w); return r ? Array(+r[2]).fill(r[1]) : [w]; });   // multisetDiff writes repeats as "I ×2"
    if (![...x].every((ch) => { const i = m.indexOf(ch); if (i >= 0) m.splice(i, 1); return i >= 0 || !/[\p{L}\p{N}]/u.test(ch); })) continue;
    const n = new Map(); m.forEach((w) => n.set(w, (n.get(w) || 0) + 1));
    d.missing = [...n].map(([w, k]) => (k > 1 ? `${w} ×${k}` : w)); d.extra.splice(d.extra.indexOf(x), 1);
  }
  return d;
}
const ORDER_RUN = 6, ORDER_SEV = 'WARN';   // WARN until measured on the finished jobs (SYSTEM-PLAN phase 1), then ERROR
// 3. Words: expected vs output PDF (per page, multiset = order-independent, then sequence for context)
const hunksOut = {};
for (const pg of S.pages) {
  const ew = words(expected[pg.page] || ''), ow = words(outTxt[pg.page] || '');
  const d = joinSpacedLetters(joinSplitNumbers(multisetDiff(ew, ow)));
  // capitals are the source's (an all-caps line keeps its edit in caps): a word missing in one case and extra in another is the same word
  // a source word broken at a line end ("lev-eraging") that the re-wrap joined ("leveraging", text_edit join_line) is the same word
  const unbreak = (w) => w.toLowerCase().replace(/(\p{L})[-‐](\p{L})/gu, '$1$2');
  for (const w of [...d.missing]) { const i = d.extra.findIndex((x) => x.toLowerCase() === w.toLowerCase() || unbreak(x) === unbreak(w)); if (i >= 0) { d.extra.splice(i, 1); d.missing.splice(d.missing.indexOf(w), 1); } }
  // ... or broken at a column end that the output's reading order no longer joins ("availa-" / "bility", ilm p13)
  for (const w of [...d.missing]) {
    const h = /^(.+[-‐])(\p{L}.*)$/u.exec(w), a = h && d.extra.indexOf(h[1]), b = h && d.extra.indexOf(h[2]);
    if (h && a >= 0 && b >= 0) { d.extra.splice(Math.max(a, b), 1); d.extra.splice(Math.min(a, b), 1); d.missing.splice(d.missing.indexOf(w), 1); }
  }
  // text on a curve (one rotated glyph per item, vno p3/p4 2026-12-09: "audio ot sn" vs "i t aud os no") splits into words by
  // glyph gaps, which change with Trebuchet's widths: the very same letters on both sides are a re-split, not lost text
  // letters and digits only: a glued source word keeps its comma ("countries,serving"), the split words do not (pov p8 2026-12-10)
  const letters = (ws) => ws.flatMap((w) => { const r = /^(.+) ×(\d+)$/.exec(w); return Array(r ? +r[2] : 1).fill(r ? r[1] : w); }).join('').toLowerCase().replace(/[^\p{L}\p{N}]/gu, '').split('').sort().join('');
  if (d.missing.length && d.extra.length && letters(d.missing) === letters(d.extra)) {
    fail('INFO', 'words split differently (same letters: text on a curve)', pg.page, `${d.missing.join(', ')} → ${d.extra.join(', ')}`);
    d.missing = []; d.extra = [];
  }
  // a Type3 font's text layer can name a glyph wrongly (logistics-network-planning p2 2026-12-18: pdf.js reads "Let’s" as
  // "Set’s"; the glyphs and PyMuPDF say "Let’s"): one letter off, on a source line set in a Type3 font, is the same word
  const t3 = (S.pages.find((x) => x.page === pg.page)?.lines || []).filter((l) => (l.fontNames || []).some((f) => /^T3Font/.test(f))).map((l) => l.text).join(' ');
  const oneOff = (a, b) => a.length === b.length && [...a].filter((ch, i) => ch !== b[i]).length === 1;
  for (const w of [...d.missing]) {
    const i = d.extra.findIndex((x) => oneOff(x, w));
    if (i >= 0 && words(t3).includes(w)) { fail('INFO', 'Type3 text layer misread (one letter, glyphs unchanged)', pg.page, `${w} → ${d.extra[i]}`); d.extra.splice(i, 1); d.missing.splice(d.missing.indexOf(w), 1); }
  }
  if (d.missing.length) fail('ERROR', 'MISSING words (in source, not in PDF)', pg.page, d.missing.join(', '));
  if (d.extra.length) fail('ERROR', 'EXTRA words (in PDF, not in source/approved map)', pg.page, d.extra.join(', '));
  if (d.missing.length || d.extra.length) hunksOut[pg.page] = seqDiff(ew, ow).slice(0, 25);
  else {
    // the same words in another order (review 2026-12-07: the bag-of-words check passed a moved sentence). Two short labels
    // swapping is extraction noise (same baseline); a run of ORDER_RUN+ words that moved is content.
    const lw = ew.map((w) => w.toLowerCase()), lo = ow.map((w) => w.toLowerCase());
    if (lw.join(' ') !== lo.join(' ')) {
      const h = seqDiff(lw, lo).filter((x) => !x.note);
      const big = h.map((x) => x.removed || x.added).filter((t) => t.split(' ').length >= ORDER_RUN);
      if (big.length) { fail(ORDER_SEV, 'ORDER: text moved (same words, another place)', pg.page, big.slice(0, 3).map((t) => `"${t.slice(0, 90)}"`).join('; ')); hunksOut[pg.page] = h.slice(0, 25); }
    }
  }
}

// 4. Numbers (document level and per page)
for (const pg of S.pages) {
  const d = joinSplitNumbers(multisetDiff(numbers(expected[pg.page] || ''), numbers(outTxt[pg.page] || '')));
  if (d.missing.length || d.extra.length) fail('ERROR', 'NUMBERS differ', pg.page, `missing: ${d.missing.join(', ') || '-'} | extra: ${d.extra.join(', ') || '-'}`);
}

// 5. Protected rows: the same count in expected and output
for (const r of rows.filter((r) => /^protected$/i.test(r.status))) {
  const allE = Object.values(expected).join(' '), allO = Object.values(outTxt).join(' ');
  const ce = countOf(allE, r.original), co = countOf(allO, r.original);
  if (ce !== co) fail('ERROR', 'PROTECTED text count changed', r.page, `${r.id} "${r.original}": expected ×${ce}, output ×${co}`);
}
// Flagged/Rejected rows must be untouched
for (const r of notApproved.filter((r) => /^(flagged|rejected)$/i.test(r.status))) {
  const pe = countOf(expected[r.page] || '', r.original), po = countOf(outTxt[r.page] || '', r.original);
  if (pe !== po) fail('ERROR', `${r.status.toUpperCase()} row was changed anyway`, r.page, `${r.id} "${r.original}" expected ×${pe}, output ×${po}`);
}

// 6. Nomenclature in output
// kept on purpose: protected / flagged rows, and approved rows that keep the source words (the user's answer "keep the old
// name in it", Burjeel "(formerly known as Tata Communications InstaCC™)" 2026-12-07)
const kept = (r) => /^(protected|flagged)$/i.test(r.status) || (/^approved$/i.test(r.status) && r.original === r.proposed);
const allOut = Object.entries(outTxt);
for (const [p, t] of allOut) {
  for (const b of nm.legacyBrands) if (new RegExp(`(^|[^A-Za-z])${b.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}(?![a-z])`).test(t)) {
    const inSrcProtected = rows.some((r) => kept(r) && r.original.includes(b));
    fail(inSrcProtected ? 'INFO' : 'ERROR', 'legacy brand token in output', +p, `${b}${inSrcProtected ? ' (covered by a protected/flagged row)' : ''}`);
  }
  for (const m of t.matchAll(/Tata Communications((?:\s+(?:[A-Z][\w®&/.-]*|for|with|as|a|and|-|&))+)/g)) {
    const phrase = ('Tata Communications' + m[1]).trim().replace(/\s+(and|with|for|as|a|-|&)$/, '');
    const ok = nm.approvedNames.some((n) => phrase.startsWith(n.name)) || /Tata Communications (Ltd|Limited)/.test(phrase);
    const firstWord = phrase.split(/\s+/).slice(0, 3).join(' '); // "Tata Communications X" — adjacent labels can run together in reading order
    // the source's own "Tata Communication X" typo fixed by an L- row is not a new name (food case study p1 2026-12-09)
    if (offSheet.some((n) => phrase.startsWith(n)) && !nm.approvedNames.some((n) => phrase.startsWith(n.name))) { fail('WARN', 'NEW "Tata Communications X" phrase not in the client list (asked)', +p, offSheet.find((n) => phrase.startsWith(n))); continue; }
    const inSource = Object.values(sourceTxt).map((s) => s.replace(/Tata\s+Communication(?!s)/g, 'Tata Communications')).some((s) => s.includes(phrase) || s.includes(firstWord));
    // the bare company name ends its line and the "X" is the next line/block in reading order (kotak p6 "Tata Communications" / "By
    // modernizing…"): most likely a line break, not a new name, so it is reported, not failed
    const ls = (O.pages.find((pg) => pg.page === +p)?.lines || []).map((l) => l.text.trim());
    // the same when a line ends inside the name ("…Tata Communications Customer Interaction" / "Platform's…", elevating p13
    // 2026-12-08) and the re-set rest of the paragraph is read later: any split of the phrase over a line end and a line start
    const w = phrase.split(/\s+/);
    const lineEnd = w.slice(2).some((x, i) => ls.some((t) => t.endsWith(w.slice(0, i + 2).join(' '))) && ls.some((t) => t.startsWith(x)));
    // never a blocker (user 2026-12-09): the file is delivered and job.mjs asks the user in QUESTIONS.md ("(asked)" rows)
    if (!ok && !inSource) fail('WARN', `NEW "Tata Communications X" phrase not in the client list${lineEnd ? ' (across a line break)' : ' (asked)'}`, +p, phrase);
  }
  // an approved product name that starts with the category term ("Tata Communications DDoS Protection") is not a branded term
  for (const c of nm.categoryTerms) for (const m of t.matchAll(new RegExp(`Tata Communications ${c}\\b`, 'g')))
    if (!nm.approvedNames.some((n) => n.name === `Tata Communications ${c}` || (n.name.startsWith(m[0] + ' ') && t.startsWith(n.name, m.index)))
        && countOf(t, m[0]) > countOf(sourceTxt[p] || '', m[0])) {   // already in the source (Yinson p3 title 2026-12-07): the source's wording
      fail('ERROR', 'category term branded', +p, `Tata Communications ${c}`); break;
    }
  for (const bad of [/™\s*\+/, /\(\s*\)/, /\bformerly known as\b/i, /\b(MCC|DCDC|GIW)\b/]) if (bad.test(t) && countOf(t, t.match(bad)[0]) > countOf(sourceTxt[p] || '', t.match(bad)[0]) && !rows.some((r) => /^(protected|flagged)$/i.test(r.status) && r.original.includes(t.match(bad)[0]))) fail('ERROR', 'leftover / forbidden pattern', +p, `${bad} in "${t.match(bad)?.[0]}"`);
  if (/\ba (?=[aeiouAEIOU])(?!uni|use|Euro|one)/.test(t)) { const m = t.match(/.{0,30}\ba [aeiouAEIOU]\w+.{0,10}/); if (m) fail('WARN', 'a/an check', +p, m[0]); }
}
// K8: "Tata Communications" or an approved product name broken over two lines (CLAUDE.md decision 2026-12-01).
// A line that ends with the first word(s) of a name, followed by a line just below it (same column) that starts with the rest.
{
  const splitNames = [...new Set(['Tata Communications', ...nm.approvedNames.map((n) => n.name)])].map((n) => n.split(/\s+/)).filter((w) => w.length > 1);
  for (const op of O.pages) for (const L of op.lines) {
    const lt = L.text.trim(); if (!lt) continue;
    const below = op.lines.filter((M) => M !== L && M.y > L.y + 0.5 && M.y <= L.y + L.size * 2.2 && M.x >= L.x - 6 && M.x <= L.x + L.w).sort((a, b) => a.y - b.y)[0];
    if (!below) continue; const mt = below.text.trim();
    names: for (const w of splitNames.sort((a, b) => b.length - a.length)) for (let k = 1; k < w.length; k++) {
      const head = w.slice(0, k).join(' '), tail = w.slice(k).join(' ');
      if (new RegExp(`(^|\\s)${reE0(head)}$`, 'i').test(lt) && new RegExp(`^${reE0(tail)}(?![\\w])`, 'i').test(mt)) { fail('WARN', 'K8 name split across lines (use &nbsp; / nowrap)', op.page, `"…${lt.slice(-30)}" / "${mt.slice(0, 40)}…" breaks "${w.join(' ')}"`); break names; }
    }
  }
}
function reE0(s) { return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); }
// ---- KNOWN-ERROR GUARDS (from earlier QC cycles, see rules/02). These check the OUTPUT regardless of the source.
const reE = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const fuzzy = (name) => name.split(/\s+/).map((w) => reE(w).replace(/-/g, '[-\\s]?')).join('[-\\s]*');
const protectedText = rows.filter(kept).map((r) => r.original).join(' \u0000 ');
for (const [p, t] of allOut) {
  // ignore old-name hits that sit inside a correct new client name ("Media Video Connect" contains "Video Connect")
  // case-insensitive, so ALL-CAPS headings with the approved name ("TATA COMMUNICATIONS GLOBAL VPN") count as correct
  const ciSplit = (s, n) => s.replace(new RegExp(n.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'gi'), ' ⟂ ');
  const tNoNew = nm.approvedNames.reduce((s, n) => ciSplit(ciSplit(s, n.name), n.name.replace(/^Tata Communications\s+/, '')),
    KEEP.reduce((s, rx) => s.replace(rx, ' '), t)); // KEEP first: an approved name can split the generic label
  // K1: approved name spelt wrongly ("Multi-Cloud Connect", wrong caps)
  for (const n of nm.approvedNames) {
    const core = n.name.replace(/^Tata Communications\s+/, ''); if (core.length < 6 || !/\s/.test(core)) continue;
    for (const m of t.matchAll(new RegExp(`\\b${fuzzy(core)}\\b`, 'gi'))) {
      if (m[0] === core || m[0].toUpperCase() === m[0] || m[0].toLowerCase() === m[0]) continue;   // all-lower = plain prose
      const cw = core.split(/\s+/), mw = m[0].split(/\s+/);   // "for MICROSOFT TEAMS": caps styling, not a misspelling
      if (cw.length === mw.length && mw.every((w, i) => w === cw[i] || w === w.toUpperCase())) continue;
      const spacingDiff = m[0].toLowerCase() !== core.toLowerCase();               // hyphen/space variant
      const brandedCaseDiff = /Tata Communications\s+$/.test(t.slice(Math.max(0, m.index - 22), m.index)); // wrong caps after the brand
      // already in the source (roaming flyer p1 2026-12-14: two separate labels "…Signalling security" + "DSX" read as one name)
      if (countOf(t, m[0]) <= countOf(sourceTxt[p] || '', m[0])) continue;
      // the source's own lower-case word after a renamed token: "Tata Communications MOVE™ platform" -> "... IoT platform" (embedded cellular p6 2026-12-15)
      const full = `Tata Communications ${m[0]}`, flat = (s) => s.replace(/\s+/g, ' ');
      if (brandedCaseDiff && !spacingDiff && approved.some((r) => +r.page === +p && full.includes(r.proposed) && flat(sourceTxt[p] || '').includes(flat(full.replace(r.proposed, r.original))))) continue;
      if (spacingDiff || brandedCaseDiff) fail('ERROR', 'K1 approved name misspelt', +p, `"${m[0]}" → must be "${core}"`);
    }
  }
  // K2/K3: old names anywhere, any case (ALL-CAPS headings, footnotes) + bare sub-brands
  for (const m of nm.mappings.filter((m) => m.status === 'CHANGE')) for (const a of m.aliases) {
    if (a.length < 5 || /^Tata Communications/i.test(a)) continue;
    const hit = tNoNew.match(new RegExp(`(^|[^\\w])${reE(a).replace(/™/g, '™?').replace(/\\\+/g, '\\+?')}(?![\\w])`, 'i'));
    if (!hit || protectedText.replace(/™/g, '').toLowerCase().includes(a.replace(/™/g, '').toLowerCase())) continue;   // ™ optional, as in hit (sheet "Video Connect™", kept "Video Connect": ultra-live-vdn 2026-12-15)
    // a capitalised name found only in lower case is plain prose ("edge infrastructure" in vayu-edge-brief 2026-12-07), not the product
    const prose = a !== a.toLowerCase() && hit[0] === hit[0].toLowerCase();
    fail(prose ? 'WARN' : 'ERROR', `K2 old product name left (any case)${prose ? ': lower-case prose, check' : ''}`, +p, `"${hit[0].trim()}" → ${m.clientName} (${m.ref})`);
  }
  { const mv = t.match(/\bMOVE\s*(™|TM\b)/); if (mv && !protectedText.includes('MOVE')) fail('ERROR', 'K3 sub-brand left', +p, `"${mv[0]}"`); }
  for (const b of ['IZO', 'Vayu', 'Kaleyra', 'Commotion', 'InstaCC', 'GlobalRapide']) { const hit = t.match(new RegExp(`\\b${b}\\b`, 'i')); if (hit && !protectedText.toLowerCase().includes(b.toLowerCase())) fail('ERROR', 'K3 sub-brand left (any case)', +p, `"${hit[0]}" in "${t.slice(Math.max(0, hit.index - 30), hit.index + 40)}"`); }
  // K4: a FLAG (awaiting) name applied anyway
  // (case-insensitive; an Approved change-map row that names it, e.g. a user decision, makes it intended)
  for (const m of nm.mappings.filter((m) => m.status === 'FLAG' && m.clientName)) {
    const nameL = m.clientName.toLowerCase(); const shortL = nameL.replace(/^tata communications\s+/, '');
    // a row whose new text breaks at a line end ("Tata Communications Global" + next line "Internet WAN") also names it
    const userApproved = approved.some((r) => { const pr = r.proposed.toLowerCase().trim(); return pr.includes(nameL) || pr.includes(shortL) || (pr.length > 'tata communications '.length && nameL.startsWith(pr)); });
    if (t.toLowerCase().includes(nameL) && !userApproved && !Object.values(sourceTxt).some((s) => s.toLowerCase().includes(nameL))) fail('ERROR', 'K4 awaiting-approval name applied', +p, `${m.clientName} (${m.why})`);
  }
  // K5: spelling against the document's own variant (CLAUDE.md decision 2026-11-27). The change map header says
  // "Spelling variant: US/American English" → flag British forms left; otherwise (UK or not stated) flag US forms left.
  const US_DOC = /spelling variant[^\n]*\b(US|American)\b/i.test(fs.readFileSync(mapF, 'utf8'));
  // a source / citation keeps the third party's spelling (grammar_scan CITE, same markers). The page text is one line
  // here, so the 60 characters around the word are judged: "…| 2. Data center demands, McKinsey, 2025 |…"
  // off-variant words grammar_scan left in a protected line (customer quote, legal, citation): one pass per occurrence
  const keptF = `${mapF.replace(/[^\\/]+$/, '')}01-analysis/grammar-candidates.json`;
  const kept = {}; for (const k of (fs.existsSync(keptF) ? readJSON(keptF).kept : null) || []) kept[`${k.page}|${k.word}`] = (kept[`${k.page}|${k.word}`] || 0) + 1;
  const isKept = (w) => kept[`${p}|${w.toLowerCase()}`] > 0 && kept[`${p}|${w.toLowerCase()}`]-- > 0;
  // a word joined by - or / is a URL slug word ("…-percent-of-organizations-experienced-…", the https far back on a wrapped line)
  const cite = (i, n = 0) => /[-\/]/.test(t[i - 1] || '') || /[-\/]/.test(t[i + n] || '') || /\b(?:sources?|references?)\s*:|,\s*(?:19|20)\d\d\b|https?:\/\/|www\./i.test(t.slice(Math.max(0, i - 60), i + 60));
  for (const [ukw, usw] of US_DOC ? [['centres', 'centers'], ['centre', 'center'], ['organisation', 'organization'], ['organisations', 'organizations'], ['optimise', 'optimize'], ['optimised', 'optimized'], ['optimisation', 'optimization'], ['colour', 'color'], ['fibre', 'fiber'], ['fuelled', 'fueled'], ['signalling', 'signaling'], ['analyse', 'analyze'], ['prioritise', 'prioritize'], ['utilise', 'utilize'], ['realise', 'realize'], ['minimise', 'minimize'], ['maximise', 'maximize'], ['customise', 'customize'], ['modelling', 'modeling'], ['labelled', 'labeled'], ['travelling', 'traveling'], ['travelled', 'traveled'], ['cancelled', 'canceled'], ['catalogue', 'catalog'], ['instil', 'instill'], ['labour', 'labor'], ['behaviour', 'behavior'], ['favour', 'favor']] : []) {
    for (const m of t.matchAll(new RegExp(`\\b${ukw}\\b`, 'gi'))) {
      const ctx = t.slice(Math.max(0, m.index - 25), m.index + ukw.length + 25);
      if (!protectedText.includes(m[0]) && !cite(m.index, m[0].length) && !isKept(m[0])) fail('ERROR', 'K5 British spelling left in a US-English document', +p, `"${m[0]}" → ${usw}  …${ctx}…`);
    }
  }
  const MIXED = /spelling variant:\s*mixed/i.test(fs.readFileSync(mapF, 'utf8'));   // no majority: source spelling kept
  if (!US_DOC && !MIXED) for (const [us, uk] of [['centers', 'centres'], ['center', 'centre'], ['organization', 'organisation'], ['organizations', 'organisations'], ['optimize', 'optimise'], ['optimized', 'optimised'], ['optimization', 'optimisation'], ['color', 'colour'], ['fiber', 'fibre'], ['fueled', 'fuelled'], ['signaling', 'signalling'], ['analyze', 'analyse'], ['prioritize', 'prioritise'], ['utilize', 'utilise'], ['realize', 'realise'], ['minimize', 'minimise'], ['maximize', 'maximise'], ['customize', 'customise'], ['modeling', 'modelling'], ['labeled', 'labelled'], ['traveling', 'travelling'], ['traveled', 'travelled'], ['canceled', 'cancelled'], ['catalog', 'catalogue']]) {
    for (const m of t.matchAll(new RegExp(`\\b${us}\\b`, 'gi'))) {
      const ctx = t.slice(Math.max(0, m.index - 25), m.index + us.length + 25);
      if (!protectedText.includes(m[0]) && !cite(m.index, m[0].length) && !isKept(m[0])) fail('ERROR', 'K5 US spelling left', +p, `"${m[0]}" → ${uk}  …${ctx}…`);
    }
  }
}
// K6: old names in file name / document title / metadata
const titles = [O.info?.Title, O.file.split(/[\\/]/).pop(), H?.title].filter(Boolean);
for (const tt of titles) for (const b of ['IZO', 'Vayu', 'Kaleyra', 'Commotion', 'InstaCC', 'Multi-Cloud']) if (new RegExp(`\\b${b}\\b`, 'i').test(tt)) {
  // a name that waits for the client's answer (a Flagged row, e.g. the end-of-life "InstaCC Dedicated", 2026-12-09) stays in
  // the title as it stays on the page: an open question, not a content error that ends the job as a tool bug
  const waits = rows.some((r) => /^flagged$/i.test(r.status) && r.original && tt.toLowerCase().includes(r.original.toLowerCase().replace(/[™®]/g, '')));
  fail(waits ? 'INFO' : 'ERROR', 'K6 old name in title/file name/metadata', 0, tt + (waits ? ' (a Flagged row: waits for the answer)' : ''));
}
if (!O.info?.Title) fail('WARN', 'K6 PDF has no Title metadata', 0, 'Set <title> in the HTML. Chrome uses it as the PDF title.');

// first-mention rule: the first occurrence of each approved name family in the document should be the full name
for (const n of nm.approvedNames) {
  const short = n.name.replace(/^Tata Communications\s+/, '');
  if (short.length < 6) continue;
  const all = allOut.map(([, t]) => t).join(' ');
  const allL = all.toLowerCase(); const iFull = allL.indexOf(n.name.toLowerCase()), iShort = all.indexOf(short);
  if (iShort >= 0 && (iFull < 0 || iShort < iFull - 0)) {
    if (iFull < 0 || iShort < iFull) fail('WARN', 'first mention is not the full name', 0, `"${short}" appears before "${n.name}"`);
  }
}

// 7. HTML ↔ PDF parity
if (H) {
  if (H.pageCount !== O.pageCount) fail('ERROR', 'HTML/PDF page count', 0, `HTML ${H.pageCount} vs PDF ${O.pageCount}`);
  H.pagesText.forEach((ht, i) => {
    const d = multisetDiff(words(ht.replace(/([A-Za-z])-[ \t]*\n\s*(?=[a-z])/g, '$1-')), words(outTxt[i + 1] || ''));
    if (d.missing.length || d.extra.length) fail('ERROR', 'HTML ≠ PDF text', i + 1, `only in HTML: ${d.missing.join(', ') || '-'} | only in PDF: ${d.extra.join(', ') || '-'}`);
  });
}

// 8. Duplicate lines in PDF text layer (text-shadow / double layers)
// a line the source itself draws twice (faux bold: Practo p6 footer CTA 2026-12-07) is the source's, not a defect; also
// once edited (text_edit paints the new text as often as the source did, sase p2 2026-12-10): the source's doubled paragraph
// at that x, within a few lines of it, covers its other lines too
const dupes = pages => { const out = []; for (const pg of pages) { const seen = new Map(); for (const l of pg.lines) { const prev = seen.get(l.text); if (prev && Math.abs(prev.y - l.y) < 4 && Math.abs(prev.x - l.x) < 4) out.push({ page: pg.page, x: l.x, y: l.y }); seen.set(l.text, l); } } return out; };
const srcDup = dupes(S.pages);
// ...or a line an approved edit re-set: the source's copies of it can read as one line (sase p1 2026-12-10), and text_edit
// paints copies only where the source has them
const fromSource = (page, l) => srcDup.some((d) => d.page === page && Math.abs(d.x - l.x) < 4 && Math.abs(d.y - l.y) < 50)
  || approved.some((r) => r.page === page && r.proposed && l.text.includes(r.proposed));
for (const pg of O.pages) {
  const seen = new Map();
  for (const l of pg.lines) { if (l.text.length < 8) continue; const k = l.text; const prev = seen.get(k); if (prev && Math.abs(prev.y - l.y) < 4 && Math.abs(prev.x - l.x) < 4 && !fromSource(pg.page, l)) fail('ERROR', 'duplicated text in PDF', pg.page, l.text.slice(0, 70)); seen.set(k, l); }
}

// 9. Change-map completeness
for (const r of rows) if (!r.source || !r.reason) fail('ERROR', 'change-map row lacks reason/source', r.page, r.id);
for (const r of rows) if (!/^(approved|protected|flagged|rejected)$/i.test(r.status)) fail('ERROR', 'unknown status', r.page, `${r.id}: ${r.status}`);

// Report
if (PAGES) { for (let i = R.length - 1; i >= 0; i--) if (R[i].page && !PAGES.has(R[i].page)) R.splice(i, 1); for (const p of Object.keys(hunksOut)) if (!PAGES.has(+p)) delete hunksOut[p]; }
const E = R.filter((x) => x.sev === 'ERROR');
let md = `# Content comparison\n\nSource: \`${S.file.split(/[\\/]/).pop()}\` → Output: \`${O.file.split(/[\\/]/).pop()}\`\nChange map: ${rows.length} rows (${approved.length} approved, ${rows.filter((r) => /protected/i.test(r.status)).length} protected, ${rows.filter((r) => /flagged/i.test(r.status)).length} flagged).\n\n${PAGES ? `**PARTIAL: pages ${[...PAGES].join(', ')} only** (plus document-level findings). Run the full check before delivery.\n\n` : ''}**Result: ${E.length ? `❌ ${E.length} errors` : '✅ no errors'}**, ${R.filter((x) => x.sev === 'WARN').length} warnings.\n\n`;
md += `| Sev | Check | Page | Detail |\n|---|---|---|---|\n` + R.map((x) => `| ${x.sev} | ${x.check} | ${x.page || '-'} | ${mdEsc(x.detail).slice(0, 400)} |`).join('\n') + '\n';
if (Object.keys(hunksOut).length) {
  md += `\n## Word-sequence diff (expected → PDF)\n`;
  for (const [p, hs] of Object.entries(hunksOut)) { md += `\n### Page ${p}\n\n`; hs.forEach((h) => { md += h.note ? `- ${h.note}\n` : `- …${h.before} **[−${h.removed || ''}]** **[+${h.added || ''}]** ${h.after}…\n`; }); }
  md += `\n_Note: reading-order differences show up as a removal plus an addition of the same words. Check them on the page image._\n`;
}
fs.writeFileSync(reportF, md);
console.log(`compare: ${E.length} errors, ${R.length - E.length} warnings/info → ${reportF}`);
process.exitCode = E.length ? 2 : 0;
