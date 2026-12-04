#!/usr/bin/env node
// Faithful first build of a rebranded HTML from the source PDF: every page is rebuilt from measured vector shapes,
// raster images, cut-out artwork (icons, logos) and LIVE text, with colours mapped to the brand palette.
// Job-specific decisions (name changes, skipped hidden lines, artwork regions, additions) live in
// <job>/02-build/auto-config.json. After the first build, edit the HTML directly (brief).
//
// Usage: node tools/auto-build.mjs <jobDir> [--pages 1,3]   (--pages: build only those pages, for T2 page swaps; FINAL-PLAN P3)
// Needs: 00-source/source.pdf, 01-analysis/source/extract.json, 01-analysis/source/graphics-only.pdf (strip-text),
//        02-build/assets/src/images.json (extract-images).
import fs from 'node:fs';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { createCanvas, loadImage } from '@napi-rs/canvas';
import { openPdf } from './lib/pdf.mjs';
import { pageShapes } from './lib/shapes.mjs';
import { ROOT } from './lib/common.mjs';

const J = path.resolve(process.argv[2] || ''); if (!fs.existsSync(path.join(J, '00-source/source.pdf'))) { console.error('Usage: auto-build.mjs <jobDir>'); process.exit(1); }
const slug = path.basename(J); const B = path.join(J, '02-build'); const W = path.join(B, 'assets/work'); fs.mkdirSync(W, { recursive: true });
const cfgFile = path.join(B, 'auto-config.json'); const cfg = fs.existsSync(cfgFile) ? JSON.parse(fs.readFileSync(cfgFile, 'utf8')) : {};
const S = 4; // artwork cut scale
const rc = (pdf, dir, scale) => { if (!fs.existsSync(path.join(dir, 'page-01.png'))) execFileSync('node', [path.join(ROOT, 'tools/render-chrome.mjs'), pdf, dir, '--scale', String(scale)]); };
rc(path.join(J, '00-source/source.pdf'), path.join(W, 'src@2'), 2);
rc(path.join(J, '01-analysis/source/graphics-only.pdf'), path.join(W, 'gfx@4'), S);
const imgs = JSON.parse(fs.readFileSync(path.join(B, 'assets/src/images.json'), 'utf8'));
const outName = process.argv.includes('--pages') ? `${slug}-t2.html` : `${slug}.html`;
const doc = await openPdf(path.join(J, '00-source/source.pdf'));

// ---------- palette mapping
// Palette: CLAUDE.md decision 2026-12-03 (Royal #003080, Cobalt #144CA7, Azure #00AAFF, Grey #717171, white). Exact hex only.
// Roles: headings Royal; sub-heads, accents and dark bands Cobalt (white text); borders, rules, icon rings Azure; body Grey.
// Light source panels/cards ('panel') become white with a 0.75 pt Azure border: no tints exist, and grey text on Azure fails contrast.
const PAL = { navy: '#003080', deep: '#144CA7', mid: '#144CA7', bright: '#144CA7', hl: '#144CA7', cyan: '#00AAFF', l1: 'panel', l2: 'panel', l3: 'panel', l4: '#00AAFF', grey: '#717171', white: '#FFFFFF' };
const rgb = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
const lum = ([r, g, b]) => 0.299 * r + 0.587 * g + 0.114 * b;
const sat = ([r, g, b]) => Math.max(r, g, b) - Math.min(r, g, b);
const toHex = (c) => '#' + c.map((v) => Math.round(Math.max(0, Math.min(255, v))).toString(16).padStart(2, '0')).join('').toUpperCase();
// Content-only mode (brief §8b, decision 2026-12-01): "keepColours": true in auto-config.json keeps the source colours
// (text sampled from the render, fills/strokes exact). Gradient shadings still use the brand gradient: check them.
function mapText(c, size, bold) {
  if (cfg.keepColours) return toHex(c);
  const L = lum(c), s = sat(c);
  if (L > 225 && s < 40) return PAL.white;
  if (s < 45) return L < 40 && size >= 11 ? PAL.navy : PAL.grey;
  const blue = c[2] > c[0] + 30;
  if (blue && L < 95) return PAL.navy;
  if (blue) return size >= 10.5 || bold ? PAL.bright : PAL.hl;
  return PAL.hl;
}
function mapFill(h, s) {
  const c = rgb(h), L = lum(c), sa = sat(c);
  if (cfg.fillMap && cfg.fillMap[h]) return cfg.fillMap[h];
  if (cfg.keepColours) return h.toUpperCase();
  if (L > 245 && sa < 12) return PAL.white;
  if (L > 225 && sa < 25) return PAL.l1;
  if (sa < 30) return s.alpha < 0.35 ? PAL.l2 : PAL.l3;
  if (c[2] > c[0] + 30) return L < 110 ? PAL.navy : (s.w > 80 && s.h > 40 ? 'grad' : PAL.bright);
  return PAL.bright; // greens / oranges / reds: placeholder only; the builder must Flag these and ask the user (decision 2026-12-03)
}

// ---------- pixel helpers
const pix = {}; async function getPix(file) { if (!pix[file]) { const im = await loadImage(fs.readFileSync(file)); const c = createCanvas(im.width, im.height); const x = c.getContext('2d'); x.drawImage(im, 0, 0); pix[file] = { w: im.width, h: im.height, d: x.getImageData(0, 0, im.width, im.height).data }; } return pix[file]; }
async function sampleColor(page, x0, y0, x1, y1) {
  const P = await getPix(path.join(W, `src@2/page-${String(page).padStart(2, '0')}.png`)); const k = 2;
  const at = (x, y) => { x = Math.max(0, Math.min(P.w - 1, Math.round(x * k))); y = Math.max(0, Math.min(P.h - 1, Math.round(y * k))); const i = (y * P.w + x) * 4; return [P.d[i], P.d[i + 1], P.d[i + 2]]; };
  const bgs = []; for (let x = x0; x <= x1; x += 2) { bgs.push(at(x, y0 - 1.5)); bgs.push(at(x, y1 + 2)); }
  const bg = bgs.sort((a, b) => lum(a) - lum(b))[Math.floor(bgs.length / 2)] || [255, 255, 255];
  const px = []; for (let y = y0; y <= y1; y += 0.5) for (let x = x0; x <= x1; x += 0.5) { const c = at(x, y); px.push([c, Math.hypot(c[0] - bg[0], c[1] - bg[1], c[2] - bg[2])]); }
  px.sort((a, b) => b[1] - a[1]); const top = px.slice(0, Math.max(3, Math.floor(px.length * 0.08)));
  if (!top.length || top[0][1] < 25) return null;
  return [0, 1, 2].map((i) => top.reduce((s, p) => s + p[0][i], 0) / top.length);
}
async function cut(page, x, y, w, h, mode, name, circle = false) {
  const P = await getPix(path.join(W, `gfx@4/page-${String(page).padStart(2, '0')}.png`));
  const X = Math.round(x * S), Y = Math.round(y * S), Wd = Math.round(w * S), Hd = Math.round(h * S);
  const c = createCanvas(Wd, Hd); const ctx = c.getContext('2d'); const id = ctx.createImageData(Wd, Hd);
  // background = median of the border pixels
  const border = []; for (let i = 0; i < Wd; i += 3) { border.push(Y * P.w + X + i, (Y + Hd - 1) * P.w + X + i); } for (let j = 0; j < Hd; j += 3) { border.push((Y + j) * P.w + X, (Y + j) * P.w + X + Wd - 1); }
  const bc = border.map((o) => [P.d[o * 4], P.d[o * 4 + 1], P.d[o * 4 + 2]]).sort((a, b) => lum(a) - lum(b)); const bg = bc[Math.floor(bc.length / 2)];
  let inkSum = [0, 0, 0], inkN = 0;
  let glyphBg = 0; if (mode === 'glyph') { const mins = []; for (let j = 0; j < Hd; j += 2) for (let i = 0; i < Wd; i += 2) { if (circle && Math.hypot(i - Wd / 2, j - Hd / 2) > Math.min(Wd, Hd) / 2 * 0.9) continue; const s0 = ((Y + j) * P.w + X + i) * 4; mins.push(Math.min(P.d[s0], P.d[s0 + 1], P.d[s0 + 2])); } mins.sort((a, b) => a - b); glyphBg = mins[Math.floor(mins.length * 0.15)] || 0; }
  for (let j = 0; j < Hd; j++) for (let i = 0; i < Wd; i++) {
    const s = ((Y + j) * P.w + X + i) * 4, o = (j * Wd + i) * 4; const p = [P.d[s], P.d[s + 1], P.d[s + 2]];
    const d = Math.hypot(p[0] - bg[0], p[1] - bg[1], p[2] - bg[2]); let a = Math.min(1, d / 120);
    if (mode === 'glyph') { if (circle && Math.hypot(i - Wd / 2, j - Hd / 2) > Math.min(Wd, Hd) / 2 * 0.93) { id.data.set([0, 0, 0, 0], o); continue; } a = Math.max(0, Math.min(1, (Math.min(...p) - glyphBg - 25) / (235 - glyphBg))); id.data.set([255, 255, 255, Math.round(a * 255)], o); continue; }
    if (a > 0.6) { inkSum = inkSum.map((v, k) => v + p[k]); inkN++; }
    const col = a > 0.01 ? p.map((v, k) => (v - (1 - a) * bg[k]) / a) : [255, 255, 255];
    id.data.set([...col.map((v) => Math.round(Math.max(0, Math.min(255, v)))), Math.round(a * 255)], o);
  }
  if (mode === 'ink') { const ink = inkN ? inkSum.map((v) => v / inkN) : [0, 0, 0]; const col = rgb(mapText(ink, 12, true) === PAL.grey ? PAL.navy : mapText(ink, 12, true)); for (let o = 0; o < id.data.length; o += 4) id.data.set(col, o); }
  ctx.putImageData(id, 0, 0); const f = `${name}.png`; fs.writeFileSync(path.join(B, 'assets', f), c.toBuffer('image/png')); return f;
}
const b64 = (f, dir = path.join(B, 'assets')) => `data:image/png;base64,${fs.readFileSync(path.join(dir, f)).toString('base64')}`;

// ---------- text: lines with style runs (same grouping as extract.mjs so line ids match)
function linesWithRuns(items, styles, H, fontNames) {
  const rows = items.filter((it) => it.str !== undefined).map((it) => { const [a, b, , , e, f] = it.transform; const size = Math.round(Math.hypot(a, b) * 10) / 10; return { str: it.str, x: e, y: H - f, w: it.width, size, font: fontNames[it.fontName] || styles[it.fontName]?.fontFamily || '' }; });
  const lines = [];
  for (const r of rows) {
    const last = lines[lines.length - 1];
    if (last && Math.abs(last.y - r.y) < Math.max(1.5, r.size * 0.3) && r.x >= last.x1 - 2 && r.x - last.x1 < r.size * 1.5) {
      const gap = r.x - last.x1; const sp = gap > r.size * 0.15 && !last.text.endsWith(' ') && !r.str.startsWith(' ') ? ' ' : '';
      last.text += sp + r.str; last.runs.push({ ...r, str: sp + r.str }); last.x1 = r.x + r.w; last.size = Math.max(last.size, r.size);
    } else if (r.str.trim() !== '') lines.push({ text: r.str, x: r.x, x1: r.x + r.w, y: r.y, size: r.size, runs: [r] });
  }
  return lines.map((l) => ({ ...l, text: l.text.replace(/\s+/g, ' ').trim() })).filter((l) => l.text);
}
const isBold = (f) => /bold|black|heavy|medium|semibold/i.test(f);
const esc = (s) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;');
const top = (baseline, size) => +(baseline - 0.8585 * size).toFixed(2); // Trebuchet MS baseline offset with line-height 1

// ---------- build
const pagesHtml = []; const report = [];
const onlyI = process.argv.indexOf('--pages'); const only = onlyI > 0 ? new Set(process.argv[onlyI + 1].split(',').map(Number)) : null;
for (let p = 1; p <= doc.numPages; p++) {
  if (only && !only.has(p)) continue; // T2: other pages are never serialised (no base64 for T0 pages)
  const page = await doc.getPage(p); const vp = page.getViewport({ scale: 1 }); const PW = vp.width, PH = vp.height;
  await page.getOperatorList();
  const tc = await page.getTextContent(); const fontNames = {}; for (const it of tc.items) if (it.fontName && !fontNames[it.fontName]) { try { fontNames[it.fontName] = page.commonObjs.get(it.fontName)?.name || ''; } catch { fontNames[it.fontName] = ''; } }
  const lines = linesWithRuns(tc.items, tc.styles, PH, fontNames);
  const pc = (cfg.pages && cfg.pages[p]) || {};
  const out = [];
  // artwork regions (config + auto icons)
  const shapes = await pageShapes(page);
  const icons = shapes.filter((s) => s.kind === 'shading' && Math.abs(s.w - s.h) < 1.5 && s.w > 20 && s.w < 60);
  const art = [...(pc.artwork || [])];
  icons.forEach((s, i) => art.push({ x: s.x0, y: s.top, w: s.w, h: s.h, mode: 'icon', name: `p${p}-icon${i + 1}`, ring: shapes.find((r) => r.kind === 'fill' && r.alpha < 0.4 && r.x0 < s.x0 && r.x1 > s.x1 && r.top < s.top && r.bot > s.bot && r.w < s.w + 16) }));
  { const complex = shapes.filter((s) => s.kind !== 'shading' && s.curved && (s.segs || 0) > 12 && s.w < 140 && s.h < 140 && !(pc.noAutoArt) && s.alpha > 0.9 && !(lum(rgb(s.color)) > 200 && sat(rgb(s.color)) < 40) && !(s.color === '#000000'));
    const clusters = []; for (const s of complex) { const b = { x0: s.x0 - 1, x1: s.x1 + 1, top: s.top - 1, bot: s.bot + 1 }; const hit = clusters.find((c) => !(b.x0 > c.x1 || b.x1 < c.x0 || b.top > c.bot || b.bot < c.top)); if (hit) { hit.x0 = Math.min(hit.x0, b.x0); hit.x1 = Math.max(hit.x1, b.x1); hit.top = Math.min(hit.top, b.top); hit.bot = Math.max(hit.bot, b.bot); } else clusters.push(b); }
    clusters.forEach((c, i) => { const inIcon = icons.some((ic) => c.x0 >= ic.x0 - 8 && c.x1 <= ic.x1 + 8 && c.top >= ic.top - 8 && c.bot <= ic.bot + 8); const inCfg = (pc.artwork || []).some((a) => c.x0 >= a.x - 1 && c.x1 <= a.x + a.w + 1 && c.top >= a.y - 1 && c.bot <= a.y + a.h + 1); if (!inIcon && !inCfg) art.push({ x: +c.x0.toFixed(2), y: +c.top.toFixed(2), w: +(c.x1 - c.x0).toFixed(2), h: +(c.bot - c.top).toFixed(2), mode: pc.autoArtMode || 'ink', name: `p${p}-art${i + 1}` }); }); }
  const inside = (s, a, pad = 0.5) => s.x0 >= a.x - pad && s.x1 <= a.x + a.w + pad && s.top >= a.y - pad && s.bot <= a.y + a.h + pad;
  const inArt = (s) => art.some((a) => inside(s, a.ring ? { x: a.ring.x0, y: a.ring.top, w: a.ring.w, h: a.ring.h } : a));
  const skipBoxes = pc.skipShapes || [];
  // shapes: big backgrounds first, then images, then the rest
  const draw = (s) => {
    if (s.w > PW - 5 && s.h > PH - 5) return ''; if (s.w < 0.3 && s.h < 0.3) return '';
    if (inArt(s) || skipBoxes.some((b) => inside(s, b, 1))) return '';
    const pos = `left:${s.x0.toFixed(2)}pt;top:${s.top.toFixed(2)}pt;width:${s.w.toFixed(2)}pt;height:${s.h.toFixed(2)}pt`;
    const round = s.curved ? (Math.abs(s.w - s.h) < 2 ? 'border-radius:50%;' : 'border-radius:3pt;') : '';
    if (s.kind === 'shading') { const vert = s.h > s.w * 1.2; return `<svg class="abs" style="${pos}" viewBox="0 0 100 100" preserveAspectRatio="none"><rect width="100" height="100" fill="url(#${vert ? 'gV' : 'gH'})"${s.curved ? ' rx="6"' : ''}/></svg>`; }
    if (s.kind === 'stroke') {
      const sov = (pc.shapeColors || []).find((o) => Math.abs(s.x0 - o.x) < 1.5 && Math.abs(s.top - o.y) < 1.5);
      const c = sov ? sov.color : (() => { const m = mapFill(s.color, s); return m === 'grad' ? PAL.bright : m === PAL.white ? PAL.white : m === PAL.l1 || m === PAL.l2 || m === PAL.l3 ? PAL.l4 : m; })();
      const lw = Math.max(0.3, Math.min(s.lw || 0.5, 4));
      if (s.h < 1.5) return `<div class="abs" style="left:${s.x0.toFixed(2)}pt;top:${(s.top + s.h / 2 - lw / 2).toFixed(2)}pt;width:${s.w.toFixed(2)}pt;height:${lw}pt;background:${c}"></div>`;
      if (s.w < 1.5) return `<div class="abs" style="left:${(s.x0 + s.w / 2 - lw / 2).toFixed(2)}pt;top:${s.top.toFixed(2)}pt;width:${lw}pt;height:${s.h.toFixed(2)}pt;background:${c}"></div>`;
      return `<div class="abs" style="${pos};border:${lw}pt solid ${c};${round}"></div>`;
    }
    const ov = (pc.shapeColors || []).find((o) => Math.abs(s.x0 - o.x) < 1.5 && Math.abs(s.top - o.y) < 1.5);
    const m = ov ? ov.color : mapFill(s.color, s);
    if (m === 'grad') return `<svg class="abs" style="${pos}" viewBox="0 0 100 100" preserveAspectRatio="none"><rect width="100" height="100" fill="url(#gH)"/></svg>`;
    if (m === 'panel') return s.w < 2.5 || s.h < 2.5 ? `<div class="abs" style="${pos};background:${PAL.l4};${round}"></div>` : `<div class="abs" style="${pos};background:#FFFFFF;border:0.75pt solid ${PAL.l4};${round}"></div>`;
    return `<div class="abs" style="${pos};background:${m};${round}"></div>`;
  };
  const drawImage = async (im) => {
    if ((pc.skipImages || []).includes(im.file)) return;
    // drop-shadow rasters lose their soft mask on extraction and come out as solid dark boxes: skip them
    { const P = await getPix(path.join(B, 'assets/src', im.file)); let dark = 0, n = 0; for (let k = 0; k < P.d.length; k += 16) { n++; const c = [P.d[k], P.d[k + 1], P.d[k + 2]]; if (lum(c) < 70 && sat(c) < 30) dark++; } let edgeDark = 0, en = 0; for (let x = 0; x < P.w; x += 3) for (const y of [1, P.h - 2]) { en++; const k = (y * P.w + x) * 4; if (lum([P.d[k], P.d[k + 1], P.d[k + 2]]) < 70) edgeDark++; } for (let y = 0; y < P.h; y += 3) for (const x of [1, P.w - 2]) { en++; const k = (y * P.w + x) * 4; if (lum([P.d[k], P.d[k + 1], P.d[k + 2]]) < 70) edgeDark++; }
      if (dark / n > 0.5 || edgeDark / en > 0.7) { report.push(`skipped shadow image ${im.file}`); return; } }
    const pl = im.placed; out.push(`<img class="abs" src="${b64(im.file, path.join(B, 'assets/src'))}" style="left:${pl.xPt}pt;top:${pl.topPt}pt;width:${pl.wPt}pt;height:${pl.hPt}pt" alt="">`);
  };
  const pageImgs = imgs.filter((i) => i.page === p && i.file); const usedImg = new Set();
  for (const s of shapes) {
    if (s.kind === 'image') { const im = pageImgs.find((i) => i.id === s.id && !usedImg.has(i)); if (im) { usedImg.add(im); await drawImage(im); } continue; }
    out.push(draw(s));
  }
  for (const im of pageImgs.filter((i) => !usedImg.has(i))) await drawImage(im);
  for (const a of art) {
    if (a.mode === 'icon') {
      const f = await cut(p, a.x, a.y, a.w, a.h, 'glyph', a.name, true);
      if (a.ring) out.push(`<div class="abs" style="left:${a.ring.x0.toFixed(2)}pt;top:${a.ring.top.toFixed(2)}pt;width:${a.ring.w.toFixed(2)}pt;height:${a.ring.h.toFixed(2)}pt;border-radius:50%;background:${PAL.cyan}"></div>`);
      out.push(`<svg class="abs" style="left:${a.x.toFixed(2)}pt;top:${a.y.toFixed(2)}pt;width:${a.w.toFixed(2)}pt;height:${a.h.toFixed(2)}pt" viewBox="0 0 100 100"><circle cx="50" cy="50" r="50" fill="url(#gD)"/></svg><img class="abs" src="${b64(f)}" style="left:${a.x.toFixed(2)}pt;top:${a.y.toFixed(2)}pt;width:${a.w.toFixed(2)}pt;height:${a.h.toFixed(2)}pt" alt="">`);
    } else {
      const f = await cut(p, a.x, a.y, a.w, a.h, a.mode, a.name || `p${p}-art-${Math.round(a.x)}-${Math.round(a.y)}`);
      // data-art="keep": logos and kept artwork; recolor.mjs / colour-check.mjs treat them as logos (never recoloured)
      out.push(`<img class="abs"${a.mode === 'keep' ? ' data-art="keep"' : ''} src="${b64(f)}" style="left:${a.x}pt;top:${a.y}pt;width:${a.w}pt;height:${a.h}pt" alt="${a.alt || ''}">`);
    }
  }
  // text
  const skip = new Set(cfg.skipLines || []); const repl = (cfg.replace || []).filter((r) => r.page === p);
  const lineStyle = cfg.lineStyle || {};
  for (let i = 0; i < lines.length; i++) {
    const id = `P${p}.L${i + 1}`; if (skip.has(id)) continue; const l = lines[i];
    // merge runs into style spans
    const spans = [];
    for (const r of l.runs) {
      const bold = isBold(r.font); const col = await sampleColor(p, r.x, r.y - r.size * 0.72, r.x + Math.max(r.w, 2), r.y + r.size * 0.05);
      const color = lineStyle[id]?.color || (col ? mapText(col, r.size, bold) : PAL.grey);
      const last = spans[spans.length - 1];
      if (last && last.bold === bold && last.color === color && Math.abs(last.size - r.size) < 0.5) last.text += r.str; else spans.push({ text: r.str, bold, color, size: r.size, raise: r.size < l.size * 0.75 });
    }
    let txt = spans.map((s) => s.text).join('');
    for (const r of repl) { // no line given: the first line on the page that still holds the text
      if (r.line ? r.line !== id : r.done || !txt.includes(r.find)) continue;
      r.done = true;
      if (!txt.includes(r.find)) { report.push(`REPLACE NOT FOUND ${id}: "${r.find}"`); continue; }
      let acc = 0; const si = spans.findIndex((s) => { const st = acc; acc += s.text.length; return txt.indexOf(r.find) >= st && txt.indexOf(r.find) + r.find.length <= acc; });
      if (si >= 0) spans[si].text = spans[si].text.replace(r.find, r.replace); else { spans.splice(0, spans.length, { ...spans[0], text: txt.replace(r.find, r.replace) }); }
      txt = spans.map((s) => s.text).join('');
    }
    const lsz = lineStyle[id]?.size || l.size;
    const html = lineStyle[id]?.html ? lineStyle[id].html : spans.map((s) => `<span style="color:${s.color};${s.bold ? 'font-weight:bold;' : ''}${Math.abs(s.size - l.size) > 0.4 ? `font-size:${s.size}pt;` : ''}${s.raise ? 'vertical-align:super;line-height:0;' : ''}">${esc(s.text).replace(/^ /, '&nbsp;')}</span>`).join('').replace(/\s{2,}/g, ' ');
    out.push(`<div class="t" data-line="${id}" style="left:${(lineStyle[id]?.x ?? l.x).toFixed(2)}pt;top:${top(l.y, lsz)}pt;font-size:${lsz}pt;${lineStyle[id]?.extra || ''}">${html}</div>`);
  }
  for (const t of (cfg.addText || []).filter((t) => t.page === p)) out.push(`<div class="t" data-line="${t.id}" style="left:${t.x}pt;top:${top(t.y, t.size)}pt;font-size:${t.size}pt;color:${t.color || PAL.grey};${t.bold ? 'font-weight:bold;' : ''}${t.extra || ''}">${esc(t.text)}</div>`);
  for (const h of (cfg.addHtml || []).filter((t) => t.page === p)) { if (h.under) out.unshift(h.html); else out.push(h.html); }
  pagesHtml.push(`<section class="page" data-page="${p}" style="width:${PW}pt;height:${PH}pt">\n${out.filter(Boolean).join('\n')}\n</section>`);
  console.log(`page ${p}: ${lines.length} lines, ${shapes.length} shapes, ${art.length} artwork`);
}
const P1 = await doc.getPage(1); const v1 = P1.getViewport({ scale: 1 });
const html = `<!doctype html>
<html lang="en-GB"><head><meta charset="utf-8">
<title>${esc(cfg.title || slug)}</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
@page { size: ${v1.width}pt ${v1.height}pt; margin: 0 }
* { box-sizing: border-box }
html, body { margin: 0; padding: 0; background: #e9eef3 }
body { font-family: "Trebuchet MS", sans-serif; color: #717171 }
.page { position: relative; overflow: hidden; background: #fff; margin: 0 auto 12pt; break-after: page; page-break-after: always }
.page:last-child { break-after: auto; page-break-after: auto }
@media print { html, body { background: #fff } .page { margin: 0 } }
.abs, .t { position: absolute }
.t { white-space: nowrap; line-height: 1 }
${cfg.css || ''}
</style></head><body>
<svg width="0" height="0" style="position:absolute"><defs>
<linearGradient id="gH" x1="0" x2="1"><stop offset="0" stop-color="#003080"/><stop offset="1" stop-color="#144CA7"/></linearGradient>
<linearGradient id="gV" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#003080"/><stop offset="1" stop-color="#144CA7"/></linearGradient>
<linearGradient id="gD" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#003080"/><stop offset="1" stop-color="#144CA7"/></linearGradient>
</defs></svg>
${pagesHtml.join('\n')}
</body></html>`;
fs.writeFileSync(path.join(B, outName), html);
console.log(`auto-build: ${pagesHtml.length} pages → ${path.join(B, outName)} (${(html.length / 1024).toFixed(0)} KB)`);
for (const r of (cfg.replace || []).filter((r) => !r.line && !r.done && (!only || only.has(r.page)))) report.push(`REPLACE NOT FOUND p${r.page}: "${r.find}"`);
if (report.length) console.log(report.join('\n'));
