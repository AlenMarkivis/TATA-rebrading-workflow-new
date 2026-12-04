#!/usr/bin/env node
// Exports every raster image in a PDF at its native resolution (PNG), with a manifest of its position.
// Usage: node tools/extract-images.mjs <file.pdf> <outDir> [--min 40]   (skip images smaller than N px)
import fs from 'node:fs';
import path from 'node:path';
import { createCanvas } from '@napi-rs/canvas';
import { openPdf, pageGraphics, ensureDir } from './lib/pdf.mjs';

const a = process.argv.slice(2); const [file, dir] = a;
const MIN = a.includes('--min') ? +a[a.indexOf('--min') + 1] : 40;
if (!dir) { console.error('Usage: extract-images.mjs <file.pdf> <outDir> [--min N]'); process.exit(1); }
ensureDir(dir);
const doc = await openPdf(file); const manifest = [];
const getObj = (pg, id) => new Promise((res) => { const store = id.startsWith('g_') ? pg.commonObjs : pg.objs; try { store.get(id, res); } catch { res(null); } setTimeout(() => res(null), 5000); });
for (let p = 1; p <= doc.numPages; p++) {
  const pg = await doc.getPage(p); const vp = pg.getViewport({ scale: 1 });
  const g = await pageGraphics(pg); const done = new Set();
  for (const im of g.images) {
    if (im.id === 'inline' || done.has(im.id)) continue; done.add(im.id);
    const obj = await getObj(pg, im.id); if (!obj) { manifest.push({ page: p, id: im.id, error: 'not retrievable' }); continue; }
    const w = obj.width, h = obj.height; if (w < MIN || h < MIN) continue;
    const c = createCanvas(w, h); const ctx = c.getContext('2d');
    if (obj.bitmap) ctx.drawImage(obj.bitmap, 0, 0);
    else if (obj.data) {
      const id = ctx.createImageData(w, h); const d = obj.data; const px = w * h;
      if (d.length === px * 4) id.data.set(d);
      else if (d.length === px * 3) for (let i = 0, j = 0; i < px; i++) { id.data[j++] = d[i * 3]; id.data[j++] = d[i * 3 + 1]; id.data[j++] = d[i * 3 + 2]; id.data[j++] = 255; }
      else if (d.length === px) for (let i = 0, j = 0; i < px; i++) { id.data[j++] = d[i]; id.data[j++] = d[i]; id.data[j++] = d[i]; id.data[j++] = 255; }
      else { manifest.push({ page: p, id: im.id, error: `unsupported data length ${d.length} for ${w}×${h}` }); continue; }
      ctx.putImageData(id, 0, 0);
    } else { manifest.push({ page: p, id: im.id, error: 'no bitmap/data' }); continue; }
    const name = `p${String(p).padStart(2, '0')}-${im.id.replace(/[^\w-]/g, '_')}.png`;
    fs.writeFileSync(path.join(dir, name), c.toBuffer('image/png'));
    manifest.push({ page: p, id: im.id, file: name, px: `${w}×${h}`, placed: { xPt: im.x, topPt: +(vp.height - im.yBottom - im.h).toFixed(1), wPt: im.w, hPt: im.h } });
  }
}
fs.writeFileSync(path.join(dir, 'images.json'), JSON.stringify(manifest, null, 1));
console.log(`images: ${manifest.filter((m) => m.file).length} exported, ${manifest.filter((m) => m.error).length} failed → ${dir}`);
