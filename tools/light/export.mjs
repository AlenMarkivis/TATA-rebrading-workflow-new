#!/usr/bin/env node
// Light redesign: light.html -> PDF with installed Chrome, after fitting each page (tools/light/render.py runs it).
// Per page: --g (vertical space) and --s (type size) are set so the content ends above the footer (or the pinned
// contact panel): tighter space first (down to x0.7), then smaller type (down to x0.85); a page that fills less than
// 85% gets looser space (up to x1.8). Usage: node tools/light/export.mjs <light.html> <out.pdf> <fit.json>
import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import puppeteer from 'puppeteer-core';
import { CHROME } from '../lib/common.mjs';

const [html, outPdf, fitJson] = process.argv.slice(2);
const browser = await puppeteer.launch({ executablePath: CHROME, headless: true, args: ['--font-render-hinting=none', '--allow-file-access-from-files'] });
const page = await browser.newPage();
await page.emulateMediaType('print');
await page.goto(pathToFileURL(path.resolve(html)).href, { waitUntil: 'networkidle0', timeout: 120000 });
await page.evaluate(() => document.fonts.ready);
const fit = await page.evaluate(() => {
  const PT = 4 / 3, res = [];
  document.querySelectorAll('.page').forEach((pg, i) => {
    if (pg.classList.contains('keep')) { res.push({ page: i + 1, over: 0, fill: 100, s: 1, g: 1 }); return; }
    const body = pg.querySelector('.body'), top = pg.getBoundingClientRect().top;
    // a pinned contact panel sits 14pt above the footer, whatever the footer's height (a footer strip is taller)
    const pin = pg.querySelector('.cta.pin'), ft = pg.querySelector('.foot');
    if (pin && ft) pin.style.bottom = `${(pg.getBoundingClientRect().bottom - ft.getBoundingClientRect().top) / PT + 14}pt`;
    const stop = () => { const c = pg.querySelector('.cta.pin') || pg.querySelector('.foot'); return c ? c.getBoundingClientRect().top - top - (c.classList.contains('cta') ? 16 : 10) * PT : pg.clientHeight - 30 * PT; };
    const measure = () => {
      let b = body.getBoundingClientRect().top - top; for (const c of body.children) b = Math.max(b, c.getBoundingClientRect().bottom - top);
      const t0 = body.getBoundingClientRect().top - top, lim = stop();
      return { over: (b - lim) / PT, fill: Math.round(100 * (b - t0) / (lim - t0)) };
    };
    let s = 1, g = 1; const set = () => { pg.style.setProperty('--s', s); pg.style.setProperty('--g', g); };
    let m = measure();
    while (m.over > 0 && g > 0.71) { g = +(g - 0.1).toFixed(2); set(); m = measure(); }
    while (m.over > 0 && s > 0.86) { s = +(s - 0.03).toFixed(2); set(); m = measure(); }
    while (m.over <= 0 && m.fill < 85 && g < 1.8) {
      const prev = g; g = +(g + 0.1).toFixed(2); set(); const n = measure();
      if (n.over > 0) { g = prev; set(); break; } m = n;
    }
    m = measure();
    res.push({ page: i + 1, over: Math.max(0, Math.round(m.over)), fill: m.fill, s, g });
  });
  return res;
});
fs.writeFileSync(fitJson, JSON.stringify(fit, null, 1));
fs.writeFileSync(outPdf, await page.pdf({ printBackground: true, preferCSSPageSize: true, margin: { top: 0, right: 0, bottom: 0, left: 0 }, tagged: true }));
await browser.close();
