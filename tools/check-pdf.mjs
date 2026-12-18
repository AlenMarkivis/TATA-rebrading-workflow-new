#!/usr/bin/env node
// PDF-level checks on the output compared with the source: metadata, fonts, embedding, links, selectable text,
// file size (WARN over 5 MB, never a blocker), printed page numbers and table-of-contents entries.
// Palette: every vector/text colour in the output must be an exact swatch hex (CLAUDE.md decision 2026-12-03).
// Usage: node tools/check-pdf.mjs <source extract.json> <output extract.json> <out.md> [--links] [--map approved-change-map.md]
// --links sends a HEAD/GET to each URL in the document (no data is sent) and reports status and redirects.
// --map: a "KEEP DESIGN (content-only)" row skips the palette check (the source colours are kept on purpose).
import fs from 'node:fs';
import { readJSON, mdEsc } from './lib/common.mjs';
import { PALETTE, OLD, OLD_ROLE as ROLE } from './lib/colours.mjs';

const a = process.argv.slice(2); const [sf, of, outF] = a; const doLinks = a.includes('--links');
if (!outF) { console.error('Usage: check-pdf.mjs <src extract.json> <out extract.json> <out.md> [--links]'); process.exit(1); }
const S = readJSON(sf), O = readJSON(of); const R = []; const add = (sev, check, page, detail) => R.push({ sev, check, page, detail });

add(S.pageCount === O.pageCount ? 'OK' : 'ERROR', 'page count', 0, `source ${S.pageCount}, output ${O.pageCount}`);
for (const op of O.pages) {
  const sp = S.pages.find((p) => p.page === op.page);
  if (sp) add(Math.abs(sp.widthPt - op.widthPt) <= 1 && Math.abs(sp.heightPt - op.heightPt) <= 1 ? 'OK' : 'ERROR', 'page size', op.page, `${sp.widthPt}×${sp.heightPt} → ${op.widthPt}×${op.heightPt} pt (${op.widthMm}×${op.heightMm} mm)`);
  if (sp && sp.lines.length && !op.lines.length) add('ERROR', 'no selectable text', op.page, 'The source page has text but the output has none. Is the text outlined or flattened?');
  if (sp && op.lines.length < sp.lines.length * 0.5) add('WARN', 'far fewer text lines', op.page, `${sp.lines.length} → ${op.lines.length}`);
  for (const f of op.fonts) {
    if (f.embedded === false) add('ERROR', 'font not embedded', op.page, f.name);
    // brand font (user 2026-12-04: a whitepaper left in Gotham was "a big miss"); symbol fonts may stay
    // a font left only for icon glyphs (Figma Type3 badges, from-contact p4 2026-12-07: no letter or digit in its text) is artwork
    const iconOnly = op.lines.filter((l) => (l.fontNames || []).includes(f.name.replace(/^[A-Z]{6}[+]/, ''))).every((l) => !/[\p{L}\p{N}]/u.test((l.text.trim().split(/\s+/)[0] || '').replace(/[À-ÿ\u0000-\u001f]/g, '')));   // shortcut: the badge is the line's first token ("åê Understand your customer"), the words after it are Trebuchet
    // a font left only on rotated text of 5pt or less is a label inside an illustration (scaling-communications p28 "AIR TICKET" 3.7pt on a drawn ticket): font_swap.py re-sets only horizontal and vertical lines
    const mine = op.lines.filter((l) => (l.fontNames || []).includes(f.name.replace(/^[A-Z]{6}[+]/, '')));
    const tinyRot = mine.length > 0 && mine.every((l) => l.rot && l.size <= 5);
    // Type3 text with glyphs the source gives no character for (fix_tounicode.py marks them with private-use codes: list numbers,
    // bullets; mobile-first-guide 2026-12-08) is kept as the source draws it (font_swap.py): reported, it cannot be re-set
    const holes = /^Type3/.test(f.name) && mine.some((l) => /[\uE000-\uF8FF]/.test(l.text));
    if (f.clipOnly) { add('INFO', 'clip-path text kept (letters show a picture through them)', op.page, f.name); continue; }
    // only on text across the page edge that the source has there too: a print slug kept as drawn (e-book p13/p14
    // 2026-12-09: stray "B0BC25" colour code; font_swap.py leaves edge text as the source draws it)
    const edge = (l, pg) => l.x < 2 || l.x + l.w > pg.widthPt - 2 || l.y > pg.heightPt - 2 || l.y - l.size < 2;
    const short = f.name.replace(/^[A-Z]{6}[+]/, '');
    if (mine.length && mine.every((l) => edge(l, op)) && sp && sp.lines.some((l) => edge(l, sp) && (l.fontNames || []).includes(short))) {
      add('INFO', 'slug text at the page edge kept as in the source', op.page, f.name); continue;
    }
    // a binary-digit texture kept as drawn (font_swap.py: blend mode; mitre p1 2026-12-11)
    if (mine.length && mine.every((l) => /^[01\s]+$/.test(l.text))) { add('INFO', 'binary-digit texture kept as drawn', op.page, f.name); continue; }
    if (!/trebuchet|symbol|dingbat|wingding/i.test(f.name)) add(iconOnly || tinyRot ? 'INFO' : holes ? 'WARN' : 'ERROR', tinyRot ? 'illustration label font kept (rotated, 5pt or less)' : iconOnly ? 'icon-only font kept' : holes ? 'text kept as drawn (glyphs with no character in the source)' : 'non-Trebuchet font', op.page, `${f.name}${iconOnly || tinyRot || holes ? '' : ' (tools/inplace/font_swap.py re-sets it)'}`);
  }
  if (sp && op.images.length < sp.images.length) add('WARN', 'fewer images than source', op.page, `${sp.images.length} → ${op.images.length} (OK if an image was rebuilt as SVG/HTML; confirm it)`);
  const bigFlat = op.images.find((im) => im.w >= op.widthPt * 0.98 && im.h >= op.heightPt * 0.98);
  const srcFlat = sp && sp.images.some((im) => im.w >= sp.widthPt * 0.98 && im.h >= sp.heightPt * 0.98) && sp.lines.length < 3;
  if (bigFlat && op.lines.length < 3) add(srcFlat ? 'WARN' : 'ERROR', srcFlat ? 'flattened page (as in the source)' : 'flattened page?', op.page, 'A full-page image with almost no live text');
}
// links: every source URL must exist in the output
const isInDesignCacheLink = (u) => {
  let s = String(u || ''); try { s = decodeURIComponent(s); } catch {}
  return /InDesign\s+ClipboardScrap\d*\.pdf/i.test(s);
};
const srcLinks = S.pages.flatMap((p) => p.links.map((l) => l.url)).filter((u) => u && !isInDesignCacheLink(u));
const outLinks = O.pages.flatMap((p) => p.links.map((l) => ({ url: l.url, page: p.page }))).filter((l) => l.url && !isInDesignCacheLink(l.url));
// D12: a hidden duplicate (overlaps another source link > 30%, as design.py dedupe_links groups them) may be dropped
// when its item keeps one link (same rule as gates.py links_ok)
const area = (r) => Math.max(0, r[2] - r[0]) * Math.max(0, r[3] - r[1]);
const inter = (a, b) => area([Math.max(a[0], b[0]), Math.max(a[1], b[1]), Math.min(a[2], b[2]), Math.min(a[3], b[3])]);
const droppedDup = (u) => S.pages.some((p) => p.links.some((l) => l.url === u && p.links.some((m) => m !== l && inter(m.rect, l.rect) > 0.3 * Math.min(area(m.rect), area(l.rect)))
  && (O.pages.find((q) => q.page === p.page)?.links || []).some((o) => inter(o.rect, l.rect) > 0)));
for (const u of new Set(srcLinks)) if (!outLinks.some((l) => l.url.replace(/\/$/, '') === u.replace(/\/$/, ''))) {
  if (droppedDup(u)) add('INFO', 'hidden duplicate link dropped (D12)', 0, u); else add('ERROR', 'source link missing in output', 0, u);
}
for (const l of outLinks) if (!srcLinks.some((u) => u.replace(/\/$/, '') === l.url.replace(/\/$/, ''))) add('WARN', 'new link (not in source); confirm it is from the reference footer', l.page, l.url);
// Twitter URLs stay as in the source (CLAUDE.md decision 2026-11-27); a source twitter.com link swapped for x.com shows up above as "missing" + "new".

// File size (CLAUDE.md decision 2026-12-01): aim ≤ 5 MB, 7 MB at most. Never a blocker: over 5 MB, ask the user.
{ const mb = fs.statSync(O.file).size / 1048576; const t = `${mb.toFixed(2)} MB`;
  add(mb <= 5 ? 'OK' : 'WARN', 'PDF file size', 0, mb <= 5 ? `${t} (≤ 5 MB)` : mb <= 7 ? `${t}: over 5 MB. Compress images; if it stays over, ask the user before delivery` : `${t}: over 7 MB. Compress images; ask the user before delivery`); }

// Palette (decision 2026-12-03): only the client swatch colours, exact hex; every other colour is flagged for the user. Raster images (photos, customer logos) are not seen here; vector
// logos and artwork are, so an off-palette colour is a WARN to classify (a logo is fine) unless it is an old-palette
// colour, which can only come from our build (ERROR).
{
  const mapI = a.indexOf('--map'); const mapTxt = mapI >= 0 && fs.existsSync(a[mapI + 1]) ? fs.readFileSync(a[mapI + 1], 'utf8') : '';
  const keep = /KEEP DESIGN/i.test(mapTxt);
  // colour-map.json "keep": approved exceptions (the Tata logo blue, user-kept colours), as qa.py's palette check.
  // The source may hold it in another colour space (Bajaj: ICC #358CCC in the source, #3D86C6 out), so inSrc misses it
  const cmF = mapI >= 0 ? a[mapI + 1].replace(/approved-change-map\.md$/, '02-inplace/colour-map.json') : '';
  const kept = new Set((cmF && cmF !== a[mapI + 1] && fs.existsSync(cmF) ? JSON.parse(fs.readFileSync(cmF, 'utf8')).keep || [] : []).map((h) => h.toUpperCase()));
  {
    // PALETTE / OLD / ROLE: tools/lib/colours.mjs (shared with colour-check.mjs and recolor.mjs)
    const rgb = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
    const near = (h) => Object.keys(PALETTE).map((p) => [p, Math.hypot(...rgb(h).map((v, i) => v - rgb(p)[i]))]).sort((x, y) => x[1] - y[1])[0];
    let bad = 0;
    for (const op of O.pages) for (const [hex, n] of op.colours || []) {
      const h = hex.toUpperCase(); if (PALETTE[h] || !/^#[0-9A-F]{6}$/.test(h)) continue; bad++;
      const [p, d] = near(h);
      const inSrc = S.pages.some((sp) => (sp.colours || []).some(([c]) => c.toUpperCase() === h));
      const old = OLD.includes(h) && !keep && !inSrc && !kept.has(h); // in the source too = a source colour, not ours
      add(old ? 'ERROR' : 'WARN', old ? 'old-palette colour (replace with its swatch role)' : inSrc && ROLE[h] ? 'source colour not in swatches: inside the colour scope recolour by role, outside keep' : 'colour not in swatches: FLAG + ask user', op.page, `${h} ×${n}; ${ROLE[h] ? 'role: ' + ROLE[h] : 'nearest ' + p + ' ' + PALETTE[p]}${d < 6 ? ' (near-miss: use the exact hex)' : ''}. ${old || ROLE[h] ? '' : 'Unless it is a vector logo or outside the colour scope, list it as an OPEN question (user 2026-12-03) and leave it unchanged until answered'}`);
    }
    if (!bad) add('OK', 'palette', 0, 'every vector and text colour is an exact client swatch hex');
  }
}

// Printed page numbers (decision 2026-12-01): a bare number (or "Page N", "N / M", "N of M") in the top 10% or bottom 15% of the page.
const pageNo = (pg) => {
  // a footnote mark is not a page number (threat-report q3-2024 p4 2026-12-11: superscript "8" after "other files" at 87%)
  const sup = (l) => pg.lines.some((o) => o !== l && o.size > l.size * 1.2 && /\p{L}/u.test(o.text) && Math.abs(o.y - l.y) < o.size && l.x >= o.x - 2 && l.x <= o.x + o.w + 2);
  const foot = pg.lines.filter((l) => l.size <= 14 && (l.y > pg.heightPt * 0.85 || l.y < pg.heightPt * 0.1) && !sup(l)).sort((a, b) => b.y - a.y);
  // several bare numbers: the lowest on the page is the folio (threat report oct-dec 2025 p18 2026-12-18: a stray "6" of an outlined "©2026" sits above the "12")
  const c = foot.map((l) => l.text.trim().match(/^(?:page\s*)?0*(\d{1,3})(?:\s*(?:\/|of)\s*\d{1,3})?$/i)).filter(Boolean);
  // no bare number: the number at the end of a footer line (multichannel p10-20 2026-12-09: font_swap.py joins the
  // source's separate "12" to "© 2023 Kaleyra Inc. All rights reserved." on the same baseline)
  if (!c.length) c.push(...foot.map((l) => l.text.trim().match(/\D\s+0*(\d{1,3})$/)).filter(Boolean));
  return c.length ? +(c.find((m) => /^\d+$/.test(m[0].trim())) || c[0])[1] : null;   // a bare number first, the lowest on the page
};
const offs = [];
let asSource = true; // every printed number equals the source's: the source's own numbering, not ours to flag
for (const op of O.pages) {
  const sp = S.pages.find((p) => p.page === op.page); const sn = sp ? pageNo(sp) : null, on = pageNo(op);
  if (on !== sn) asSource = false;
  if (sn != null && on == null) add('ERROR', 'page number missing', op.page, `the source shows "${sn}", the output shows none`);
  else if (sn != null && on !== sn) add('ERROR', 'page number differs from source', op.page, `source ${sn}, output ${on}`);
  else if (sn == null && on != null) add('INFO', 'page number added (not in source)', op.page, `${on}: OK if it follows the reference footer`);
  if (on != null) offs.push([op.page, on - op.page]);
}
if (!asSource && offs.length > 1 && new Set(offs.map(([, o]) => o)).size > 1) add('ERROR', 'page numbers out of sequence', 0, offs.map(([p, o]) => `p${p}→${p + o}`).join(', '));
else if (offs.length) add('OK', 'page numbers', 0, `${offs.length} page(s) numbered, in sequence (printed = physical ${offs[0][1] >= 0 ? '+' : ''}${offs[0][1]})`);

// Table of contents (decision 2026-12-01): each entry "Heading …… N" must name a heading found on page N (offset by the
// printed-number offset). Checked on the output and the source: an entry already wrong in the source is a WARN (flag it), not an ERROR.
const norm = (s) => s.toLowerCase().normalize('NFKD').replace(/[^a-z0-9]/g, '');
function tocCheck(D) {
  const res = []; const off = (() => { const o = D.pages.map((p) => [p.page, pageNo(p)]).filter(([, n]) => n != null).map(([p, n]) => n - p); return o.length ? o[0] : 0; })();
  for (const pg of D.pages.slice(0, 4)) {
    const h = pg.lines.find((l) => /^(table of )?contents$/i.test(l.text.trim())); if (!h) continue;
    const rows = []; for (const l of [...pg.lines].filter((l) => l.y > h.y + 1).sort((a, b) => a.y - b.y || a.x - b.x)) { const r = rows.find((r) => Math.abs(r.y - l.y) < 2.5); if (r) r.parts.push(l); else rows.push({ y: l.y, parts: [l] }); }
    for (const r of rows) {
      const txt = r.parts.sort((a, b) => a.x - b.x).map((l) => l.text).join(' ').replace(/\s+/g, ' ').trim();
      const m = txt.match(/^(.*?[A-Za-z].*?)[\s.·…_–-]*\s(\d{1,3})$/) || txt.match(/^(\d{1,3})\s+(.*[A-Za-z].*)$/); if (!m) continue;
      const [title, n] = /^\d/.test(m[1]) ? [m[2], +m[1]] : [m[1], +m[2]]; const key = norm(title).slice(0, 30); if (key.length < 3) continue;
      const target = n - off; const hit = (p) => p.page !== pg.page && p.lines.some((l) => norm(l.text).includes(key) || (norm(l.text).length >= 8 && key.startsWith(norm(l.text))));
      const tp = D.pages.find((p) => p.page === target);
      res.push({ toc: pg.page, title, n, ok: !!(tp && hit(tp)), found: D.pages.filter(hit).map((p) => p.page + off) });
    }
  }
  return res;
}
const tocO = tocCheck(O), tocS = tocCheck(S);
for (const e of tocO) {
  if (e.ok) continue; const s = tocS.find((x) => norm(x.title) === norm(e.title));
  // source TOC page with no extractable text (reimagine-cx p2, 2026-12-08): the source cannot be compared, so flag it, don't block
  const unread = !s && !S.pages.find((p) => p.page === e.toc)?.lines.length;
  const warn = (s && !s.ok) || unread;
  add(warn ? 'WARN' : 'ERROR', s && !s.ok ? 'TOC entry already wrong in the source: flag it, don\'t fix' : unread ? 'TOC entry does not match its page (source TOC text unreadable, cannot compare: check by eye)' : 'TOC entry does not match its page', e.toc, `"${e.title}" → ${e.n}; ${e.found.length ? `heading found on page ${e.found.join(', ')}` : 'heading not found anywhere'}`);
}
if (tocO.length) add('OK', 'table of contents', 0, `${tocO.length} entries checked, ${tocO.filter((e) => e.ok).length} match`);
else if (tocS.length) add('ERROR', 'table of contents missing', 0, `the source has a TOC with ${tocS.length} entries; none found in the output`);
if (doLinks) {
  for (const u of new Set(outLinks.map((l) => l.url).filter((u) => /^https?:/.test(u)))) {
    try {
      const r = await fetch(u, { method: 'GET', redirect: 'manual', signal: AbortSignal.timeout(15000), headers: { 'user-agent': 'Mozilla/5.0 link-check' } });
      const loc = r.headers.get('location');
      // 401/403/429/999 = the site blocks automated checks (LinkedIn); a URL kept from the source is not ours to fix
      const blocked = [401, 403, 429, 999].includes(r.status), inSrc = srcLinks.some((s) => s.replace(/\/$/, '') === u.replace(/\/$/, ''));
      add(r.status < 300 ? 'OK' : r.status < 400 || blocked || inSrc ? 'WARN' : 'ERROR', blocked ? 'link status (site blocks automated checks)' : inSrc && r.status >= 400 ? 'link status (same URL as the source: flag it)' : 'link status', 0, `${u} → ${r.status}${loc ? ' → ' + loc : ''}${loc && /login|signin|auth/i.test(loc) ? ' (LOGIN REDIRECT: flag it)' : ''}`);
    } catch (e) { add('WARN', 'link unreachable from this machine', 0, `${u}: ${e.message}`); }
  }
}
const E = R.filter((r) => r.sev === 'ERROR').length;
const md = `# PDF checks\n\n**Result: ${E ? `❌ ${E} errors` : '✅ no errors'}**\n\n| Sev | Check | Page | Detail |\n|---|---|---|---|\n` + R.map((r) => `| ${r.sev} | ${r.check} | ${r.page || '-'} | ${mdEsc(r.detail)} |`).join('\n') + '\n';
fs.writeFileSync(outF, md);
console.log(`check-pdf: ${E} errors, ${R.filter((r) => r.sev === 'WARN').length} warnings → ${outF}`);
process.exitCode = E ? 2 : 0;
