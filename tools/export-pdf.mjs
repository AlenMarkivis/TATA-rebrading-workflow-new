#!/usr/bin/env node
// HTML → PDF with installed Chrome. The page size comes from the source PDF, so it always matches.
// Usage: node tools/export-pdf.mjs <file.html> <out.pdf> --source <source.pdf>
// If out.pdf is locked (open in a viewer), writes <name>_UPDATED.pdf instead and says so.
import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import puppeteer from 'puppeteer-core';
import { CHROME } from './lib/common.mjs';
import { openPdf } from './lib/pdf.mjs';

const args = process.argv.slice(2);
const [html, outPdf] = args; const srcI = args.indexOf('--source');
if (!html || !outPdf || srcI < 0) { console.error('Usage: export-pdf.mjs <file.html> <out.pdf> --source <source.pdf>'); process.exit(1); }
const src = await openPdf(args[srcI + 1]);
const p1 = (await src.getPage(1)).getViewport({ scale: 1 });
const sizes = []; for (let i = 1; i <= src.numPages; i++) { const v = (await src.getPage(i)).getViewport({ scale: 1 }); sizes.push(`${v.width}x${v.height}`); }
if (new Set(sizes).size > 1) console.warn('WARNING: the source has mixed page sizes', [...new Set(sizes)], '— the HTML must set a named @page per section.');

const browser = await puppeteer.launch({ executablePath: CHROME, headless: true, args: ['--font-render-hinting=none'] });
const page = await browser.newPage();
await page.goto(pathToFileURL(path.resolve(html)).href, { waitUntil: 'networkidle0', timeout: 120000 });
await page.evaluate(() => document.fonts.ready);
const pdf = await page.pdf({ width: `${p1.width / 72}in`, height: `${p1.height / 72}in`, printBackground: true, preferCSSPageSize: true, margin: { top: 0, right: 0, bottom: 0, left: 0 }, tagged: true, outline: false });
await browser.close();

let target = outPdf;
try { if (fs.existsSync(target)) fs.copyFileSync(target, target.replace(/\.pdf$/i, '.bak.pdf')); fs.writeFileSync(target, pdf); }
catch (e) { target = outPdf.replace(/\.pdf$/i, '_UPDATED.pdf'); fs.writeFileSync(target, pdf); console.warn(`LOCKED: ${outPdf} is open → wrote ${target}`); }
const out = await openPdf(target);
console.log(`OK ${target}: ${out.numPages} pages (source ${src.numPages}) at ${p1.width}×${p1.height}pt${out.numPages !== src.numPages ? '  ❌ PAGE COUNT MISMATCH' : ''}`);
