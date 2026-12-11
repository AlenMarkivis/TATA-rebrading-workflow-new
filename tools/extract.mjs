#!/usr/bin/env node
// Usage: node tools/extract.mjs <file.pdf> <outDir> [--render] [--scale 1.5]
// Writes: extract.json (full machine data), text.md (page-by-page text, compact),
//         layout.md (page sizes, fonts, colours, images, links), pages/page-NN.png (with --render)
import fs from 'node:fs';
import path from 'node:path';
import { openPdf, itemsToLines, pageGraphics, renderPage, mm, ensureDir } from './lib/pdf.mjs';

const [file, outDir, ...rest] = process.argv.slice(2);
if (!file || !outDir) { console.error('Usage: extract.mjs <file.pdf> <outDir> [--render] [--scale N]'); process.exit(1); }
const doRender = rest.includes('--render');
const scale = rest.includes('--scale') ? +rest[rest.indexOf('--scale') + 1] : 1.5;
ensureDir(outDir);

const doc = await openPdf(file);
const meta = await doc.getMetadata().catch(() => ({}));
const out = { file: path.resolve(file), pageCount: doc.numPages, info: meta.info || {}, pages: [] };
const fontsAll = new Map(); const coloursAll = new Map();

for (let p = 1; p <= doc.numPages; p++) {
  const page = await doc.getPage(p);
  const vp = page.getViewport({ scale: 1 });
  const tc = await page.getTextContent({ includeMarkedContent: false });
  const lines = itemsToLines(tc.items, tc.styles, vp.height);
  // an internal link names its target page by object number, which a rebuild renumbers (reimagine-cx 2026-12-08: 37
  // "missing" links, all 200 present): compare by page number and view instead
  const destOf = async (d) => {
    try {
      const arr = typeof d === 'string' ? await doc.getDestination(d) : d;
      if (Array.isArray(arr) && arr[0] && typeof arr[0] === 'object') return `#page:${(await doc.getPageIndex(arr[0])) + 1}`;   // the view (Fit / XYZ) is rewritten on save: the page is what counts
      // a bare 0-based page number instead of a page ref (ten-questions 2026-12-09: [5, Fit]; PyMuPDF saves it as a ref)
      if (Array.isArray(arr) && Number.isInteger(arr[0])) return `#page:${arr[0] + 1}`;
    } catch {}
    return `#dest:${JSON.stringify(d)}`;
  };
  const ann = await Promise.all((await page.getAnnotations()).filter((a) => a.subtype === 'Link')
    .map(async (a) => ({ url: a.url || a.unsafeUrl || (a.dest ? await destOf(a.dest) : ''), rect: a.rect.map((v) => +v.toFixed(1)) })));
  const g = await pageGraphics(page);
  // font names live in commonObjs after getOperatorList
  const fontIds = [...new Set(tc.items.map((i) => i.fontName).filter(Boolean))];
  const fonts = fontIds.map((id) => { try { const f = page.commonObjs.get(id); return { id, name: f?.name || id, embedded: !f?.missingFile, family: tc.styles[id]?.fontFamily, ...((g.clipOnly || []).includes(id) ? { clipOnly: true } : {}) }; } catch { return { id, name: id, family: tc.styles[id]?.fontFamily }; } });
  fonts.forEach((f) => fontsAll.set(f.name, f));
  // weight per line from the real font names (Gotham-Bold, TrebuchetMS-Bold…): b = bold/black/heavy/semibold/medium, r = regular, m = mixed
  const W = (n) => (/(bold|black|heavy|semibold|demi|medium|-bd|extrab)/i.test(n || "") ? "b" : "r");
  const fname = Object.fromEntries(fonts.map((f) => [f.id, f.name]));
  for (const l of lines) { const ws = [...new Set((l.fids || []).map((id) => W(fname[id])))]; l.weight = ws.length === 1 ? ws[0] : "m"; l.fontNames = [...new Set((l.fids || []).map((id) => (fname[id] || id).replace(/^[A-Z]{6}[+]/, "")))]; if (l.weight === "m") l.boldText = (l.parts || []).filter(([, id]) => W(fname[id]) === "b").map(([s]) => s).join(" ").replace(/s+/g, " ").trim(); delete l.fids; delete l.parts; }
  g.colours.forEach(([c, n]) => coloursAll.set(c, (coloursAll.get(c) || 0) + n));
  const pg = { page: p, widthPt: +vp.width.toFixed(2), heightPt: +vp.height.toFixed(2), widthMm: mm(vp.width), heightMm: mm(vp.height), rotation: page.rotate, orientation: vp.width > vp.height ? 'landscape' : 'portrait', lines, links: ann, images: g.images, colours: g.colours, fonts };
  if (doRender) { const r = await renderPage(page, scale, path.join(ensureDir(path.join(outDir, 'pages')), `page-${String(p).padStart(2, '0')}.png`)); pg.render = r; }
  out.pages.push(pg);
}
fs.writeFileSync(path.join(outDir, 'extract.json'), JSON.stringify(out, null, 1));

// text.md — the one file Claude reads for content. Line ids (P#.L#) are used by the change map.
let t = `# Text extraction — ${path.basename(file)}\n\nPages: ${out.pageCount}. Line ids are \`P<page>.L<line>\`; y = distance from top in pt; size in pt.\n`;
for (const pg of out.pages) {
  t += `\n## Page ${pg.page}  (${pg.widthMm}×${pg.heightMm} mm, ${pg.orientation})\n\n`;
  pg.lines.forEach((l, i) => { t += `- P${pg.page}.L${i + 1} [y${Math.round(l.y)} x${Math.round(l.x)} ${l.size}pt${l.rot ? ' rot' : ''}] ${l.text}\n`; });
  if (!pg.lines.length) t += `- (no extractable text — image-only page: OCR / manual transcription required)\n`;
}
fs.writeFileSync(path.join(outDir, 'text.md'), t);

// layout.md — structure summary
let L = `# Layout profile — ${path.basename(file)}\n\n| Page | Size (pt) | Size (mm) | Orientation | Rotation | Lines | Images | Links |\n|---|---|---|---|---|---|---|---|\n`;
for (const pg of out.pages) L += `| ${pg.page} | ${pg.widthPt}×${pg.heightPt} | ${pg.widthMm}×${pg.heightMm} | ${pg.orientation} | ${pg.rotation} | ${pg.lines.length} | ${pg.images.length} | ${pg.links.length} |\n`;
L += `\n## Fonts\n\n` + [...fontsAll.values()].map((f) => `- ${f.name} (${f.family || ''})${f.embedded === false ? ' — NOT EMBEDDED' : ''}`).join('\n');
L += `\n\n## Most used fill/stroke colours\n\n` + [...coloursAll.entries()].sort((a, b) => b[1] - a[1]).slice(0, 25).map(([c, n]) => `- \`${c}\` × ${n}`).join('\n');
L += `\n\n## Images (position in pt from bottom-left)\n\n`;
for (const pg of out.pages) for (const im of pg.images) L += `- p${pg.page} ${im.id}: x${im.x} y${im.yBottom} ${im.w}×${im.h}pt (source ${im.srcW ?? '?'}×${im.srcH ?? '?'}px${im.srcW && im.w ? `, ~${Math.round(im.srcW / (im.w / 72))} ppi` : ''})\n`;
L += `\n## Links\n\n`;
for (const pg of out.pages) for (const l of pg.links) L += `- p${pg.page}: ${l.url || '(no url)'}  rect ${l.rect.join(',')}\n`;
L += `\n## Font sizes used (pt → line count)\n\n`;
const sz = new Map(); out.pages.forEach((pg) => pg.lines.forEach((l) => sz.set(l.size, (sz.get(l.size) || 0) + 1)));
L += [...sz.entries()].sort((a, b) => b[0] - a[0]).map(([s, n]) => `${s}pt×${n}`).join(', ') + '\n';
fs.writeFileSync(path.join(outDir, 'layout.md'), L);

console.log(`OK ${path.basename(file)}: ${out.pageCount} pages, ${out.pages.reduce((a, p) => a + p.lines.length, 0)} lines, ${out.pages.reduce((a, p) => a + p.images.length, 0)} images, ${out.pages.reduce((a, p) => a + p.links.length, 0)} links → ${outDir}`);
