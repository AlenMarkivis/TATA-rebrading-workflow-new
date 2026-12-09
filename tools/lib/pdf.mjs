// Shared pdf.js helpers (Node). pdf.js is the "independent" renderer/extractor —
// Chrome is used only for HTML→PDF export, never to verify its own output.
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import * as pdfjs from 'pdfjs-dist/legacy/build/pdf.mjs';

const require = createRequire(import.meta.url);
const pdfjsDir = path.dirname(require.resolve('pdfjs-dist/package.json'));

export async function openPdf(file) {
  const data = new Uint8Array(fs.readFileSync(file));
  return pdfjs.getDocument({
    data,
    standardFontDataUrl: path.join(pdfjsDir, 'standard_fonts') + path.sep,
    cMapUrl: path.join(pdfjsDir, 'cmaps') + path.sep,
    cMapPacked: true,
    useSystemFonts: false,
    verbosity: 0,
  }).promise;
}

const PT_TO_MM = 25.4 / 72;
export const mm = (pt) => Math.round(pt * PT_TO_MM * 10) / 10;

// Merge pdf.js text items into lines (same baseline, close x) with font info.
export function itemsToLines(items, styles, viewportHeight) {
  const rows = items
    .filter((it) => it.str !== undefined)
    .map((it) => {
      const [a, b, , d, e, f] = it.transform;
      const size = Math.round(Math.hypot(a, b) * 10) / 10;
      return {
        str: it.str, x: e, y: viewportHeight - f, w: it.width, h: it.height || size,
        size, font: styles[it.fontName]?.fontFamily || it.fontName, fontId: it.fontName,
        eol: it.hasEOL, rot: Math.abs(b) > 0.01 ? 1 : 0, scaleY: d,
      };
    });
  const lines = [];
  const near = (l, r, gap) => l && Math.abs(l.y - r.y) < Math.max(1.5, r.size * 0.3) && r.x >= l.x1 - 2 && r.x - l.x1 < r.size * gap;
  for (const r of rows) {
    const prev = lines[lines.length - 1];
    // an item drawn later in the stream but continuing an earlier line (an in-place edit's new word) joins that line
    const last = near(prev, r, 1.5) ? prev : lines.findLast((l) => near(l, r, 0.5));
    if (last) {
      const gap = r.x - last.x1;
      last.text += (gap > r.size * 0.15 && !last.text.endsWith(' ') && !r.str.startsWith(' ') ? ' ' : '') + r.str;
      if (r.str.trim()) last.x1 = r.x + r.w; // a space used as a tab can be 600 pt wide: it is not ink
      last.sizes.add(r.size); last.fonts.add(r.font); last.fids.add(r.fontId); last.parts.push([r.str, r.fontId]);
    } else if (r.str.trim() !== '' || (last && r.str === ' ')) {
      if (r.str.trim() === '') continue;
      lines.push({ text: r.str, x: r.x, x1: r.x + r.w, y: r.y, size: r.size, sizes: new Set([r.size]), fonts: new Set([r.font]), fids: new Set([r.fontId]), parts: [[r.str, r.fontId]], rot: r.rot });
    }
  }
  // reading order: a line drawn after the line printed below it in its column (an in-place edit re-sets a line at the
  // end of the stream) goes back under the line above it. Lines already in order never move.
  const col = (a, b) => Math.abs(a.x - b.x) <= 4;
  for (const L of [...lines]) {
    const i = lines.indexOf(L);
    const below = lines.findIndex((n) => n !== L && col(n, L) && n.y > L.y && n.y - L.y <= 2 * L.size);
    if (below === -1 || below > i) continue;
    const above = lines.filter((m) => m !== L && col(m, L) && m.y < L.y && L.y - m.y <= 2 * L.size).sort((a, b) => b.y - a.y)[0];
    if (!above) continue;
    lines.splice(i, 1); lines.splice(lines.indexOf(above) + 1, 0, L);
  }
  return lines.map((l) => ({
    text: l.text.replace(/\s+/g, ' ').trim(), x: +l.x.toFixed(1), y: +l.y.toFixed(1), w: +(l.x1 - l.x).toFixed(1),
    size: Math.max(...l.sizes), fonts: [...l.fonts], fids: [...l.fids], parts: l.parts, rot: l.rot,
  })).filter((l) => l.text);
}

// Collect image placements and fill colours from the operator list.
export async function pageGraphics(page) {
  const ops = await page.getOperatorList();
  const O = pdfjs.OPS;
  const images = []; const colours = new Map();
  // fonts drawn only as a clipping path (text render mode 4-7: letters that show a picture through them, juniper p1
  // 2026-12-09): artwork, not live text for the brand-font check
  const clipFonts = new Set(), seenFonts = new Set(); let mode = 0, font = null;
  let ctm = [1, 0, 0, 1, 0, 0]; const stack = [];
  const mul = (m, n) => [m[0]*n[0]+m[2]*n[1], m[1]*n[0]+m[3]*n[1], m[0]*n[2]+m[2]*n[3], m[1]*n[2]+m[3]*n[3], m[0]*n[4]+m[2]*n[5]+m[4], m[1]*n[4]+m[3]*n[5]+m[5]];
  for (let i = 0; i < ops.fnArray.length; i++) {
    const fn = ops.fnArray[i]; const args = ops.argsArray[i];
    if (fn === O.save) stack.push(ctm);
    else if (fn === O.restore) ctm = stack.pop() || ctm;
    else if (fn === O.transform) ctm = mul(ctm, args);
    else if (fn === O.setTextRenderingMode) mode = args[0];
    else if (fn === O.setFont) font = args[0];
    else if ((fn === O.showText || fn === O.showSpacedText || fn === O.nextLineShowText || fn === O.nextLineSetSpacingShowText) && font) (mode >= 4 ? clipFonts : seenFonts).add(font);
    else if (fn === O.paintImageXObject || fn === O.paintInlineImageXObject || fn === O.paintImageMaskXObject) {
      const x = ctm[4], y = ctm[5], w = Math.hypot(ctm[0], ctm[1]), h = Math.hypot(ctm[2], ctm[3]);
      images.push({ id: typeof args[0] === 'string' ? args[0] : 'inline', x: +x.toFixed(1), yBottom: +y.toFixed(1), w: +w.toFixed(1), h: +h.toFixed(1), srcW: args[1], srcH: args[2] });
    } else if (fn === O.setFillRGBColor || fn === O.setStrokeRGBColor) {
      const hex = typeof args[0] === 'string' ? args[0] : '#' + [...args].slice(0, 3).map((v) => Math.round(v).toString(16).padStart(2, '0')).join('');
      colours.set(hex.toUpperCase(), (colours.get(hex.toUpperCase()) || 0) + 1);
    }
  }
  return { images, colours: [...colours.entries()].sort((a, b) => b[1] - a[1]), clipOnly: [...clipFonts].filter((f) => !seenFonts.has(f)) };
}

export async function renderPage(page, scale, outFile) {
  const { createCanvas } = await import('@napi-rs/canvas');
  const vp = page.getViewport({ scale });
  const canvas = createCanvas(Math.ceil(vp.width), Math.ceil(vp.height));
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = '#ffffff'; ctx.fillRect(0, 0, canvas.width, canvas.height);
  await page.render({ canvasContext: ctx, viewport: vp }).promise;
  fs.writeFileSync(outFile, canvas.toBuffer('image/png'));
  return { w: canvas.width, h: canvas.height };
}

// Word tokens for diffing. Keeps ™ ® © % + as separate tokens so leftovers are caught.
export function words(text) {
  return text
    .replace(/[‘’]/g, "'").replace(/[“”]/g, '"').replace(/[–—‐‑]/g, '-')
    .replace(/[­\u0000-\u0008\u000e-\u001f]/g, '').replace(/ﬁ/g, 'fi').replace(/ﬂ/g, 'fl')   // control codes (tco p7 U+001F) are no words
    .replace(/([™®©])/g, ' $1 ')
    .split(/\s+/).map((w) => w.replace(/^[("'\[]+|[)"'\],.;:!?]+$/g, '')).filter(Boolean);
}

// unit only when no letter follows it: "Figure 10" + next line "Managed" was read as "10M" (jenkins p7)
export const NUM_RE = /(?:[$€£₹]\s?)?\d[\d,]*(?:\.\d+)?(?:\s?(?:%|\+|x|X|ms|Gbps|Mbps|Tbps|GB|TB|MB|K|M|B|bn|mn|km|hrs?|hours|days|weeks|months|years|countries|cities|PoPs)(?![A-Za-z]))?/g;
export function numbers(text) {
  return (text.match(NUM_RE) || []).map((n) => n.replace(/\s+/g, ''));
}

export function ensureDir(d) { fs.mkdirSync(d, { recursive: true }); return d; }
