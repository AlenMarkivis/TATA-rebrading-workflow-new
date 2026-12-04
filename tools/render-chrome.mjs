#!/usr/bin/env node
// Second renderer: pdf.js running inside real Chrome (browser canvas handles transparency, soft masks and blend
// modes that the Node canvas gets wrong). Use it when the Node render shows black boxes or missing parts.
// Usage: node tools/render-chrome.mjs <file.pdf> <outDir> [--scale 1.5] [--pages 2,3]
import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { createRequire } from 'node:module';
import puppeteer from 'puppeteer-core';
import { CHROME, parsePages } from './lib/common.mjs';

const a = process.argv.slice(2); const [file, dir] = a;
const scale = a.includes('--scale') ? +a[a.indexOf('--scale') + 1] : 1.5; const PAGES = parsePages(a);
if (!dir) { console.error('Usage: render-chrome.mjs <file.pdf> <outDir> [--scale N]'); process.exit(1); }
fs.mkdirSync(dir, { recursive: true });
const require = createRequire(import.meta.url);
const pdfjsDir = path.dirname(require.resolve('pdfjs-dist/package.json'));
const browser = await puppeteer.launch({ executablePath: CHROME, headless: true, args: ['--allow-file-access-from-files'] });
const page = await browser.newPage();
const shell = path.join(dir, '.render.html');
fs.writeFileSync(shell, `<!doctype html><meta charset="utf-8"><body><script type="module">
import * as pdfjs from '${pathToFileURL(path.join(pdfjsDir, 'build/pdf.mjs')).href}';
pdfjs.GlobalWorkerOptions.workerSrc = '${pathToFileURL(path.join(pdfjsDir, 'build/pdf.worker.mjs')).href}';
window.renderAll = async (b64, scale, only) => {
  const data = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
  const doc = await pdfjs.getDocument({ data, cMapUrl: '${pathToFileURL(path.join(pdfjsDir, 'cmaps')).href}/', cMapPacked: true, standardFontDataUrl: '${pathToFileURL(path.join(pdfjsDir, 'standard_fonts')).href}/' }).promise;
  const out = [];
  for (let p = 1; p <= doc.numPages; p++) {
    if (only && !only.includes(p)) { out.push(null); continue; }
    const pg = await doc.getPage(p); const vp = pg.getViewport({ scale });
    const c = document.createElement('canvas'); c.width = Math.ceil(vp.width); c.height = Math.ceil(vp.height);
    const ctx = c.getContext('2d'); ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, c.width, c.height);
    await pg.render({ canvasContext: ctx, viewport: vp }).promise; out.push(c.toDataURL('image/png'));
  }
  return out;
};
window.ready = true;
</script>`);
await page.goto(pathToFileURL(shell).href);
await page.waitForFunction('window.ready === true', { timeout: 30000 });
const pages = await page.evaluate((b64, s, only) => window.renderAll(b64, s, only), fs.readFileSync(file).toString('base64'), scale, PAGES ? [...PAGES] : null);
await browser.close(); fs.rmSync(shell);
pages.forEach((d, i) => d && fs.writeFileSync(path.join(dir, `page-${String(i + 1).padStart(2, '0')}.png`), Buffer.from(d.split(',')[1], 'base64')));
console.log(`render-chrome: ${pages.filter(Boolean).length} pages → ${dir}`);
