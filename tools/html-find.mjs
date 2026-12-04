#!/usr/bin/env node
// Search the job HTML without dumping embedded images. data: URIs are collapsed to "data:…(NNkB)", so a match
// prints only the surrounding markup. Use this instead of grep/sed/cat on the HTML (it is 1–15 MB of base64).
// Usage: node tools/html-find.mjs <file.html> "<regex>" [--ctx 120] [--max 40] [--i]
//   prints: page N | char offset | …context…   (page = the enclosing <section class="page" data-page="N">)
import fs from 'node:fs';

const a = process.argv.slice(2);
const [file, pat] = a;
if (!file || !pat) { console.error('Usage: html-find.mjs <file.html> "<regex>" [--ctx 120] [--max 40] [--i]'); process.exit(1); }
const ctx = a.includes('--ctx') ? +a[a.indexOf('--ctx') + 1] : 120;
const max = a.includes('--max') ? +a[a.indexOf('--max') + 1] : 40;
const raw = fs.readFileSync(file, 'utf8');
const html = raw.replace(/data:[a-z]+\/[a-z0-9.+-]+;base64,[A-Za-z0-9+/=]+/g, (m) => `data:…(${Math.round(m.length * 0.75 / 1024)}kB)`);
const pages = []; const pr = /<section[^>]*data-page="(\d+)"/g; let m;
while ((m = pr.exec(html))) pages.push([m.index, m[1]]);
const pageAt = (i) => { let p = '-'; for (const [at, n] of pages) { if (at <= i) p = n; else break; } return p; };
const re = new RegExp(pat, 'g' + (a.includes('--i') ? 'i' : ''));
let n = 0;
while ((m = re.exec(html)) && n < max) {
  n++; const s = Math.max(0, m.index - ctx), e = Math.min(html.length, m.index + m[0].length + ctx);
  console.log(`p${pageAt(m.index)} @${m.index} | ${html.slice(s, e).replace(/\s+/g, ' ')}`);
  if (m[0] === '') re.lastIndex++;
}
const total = (html.match(new RegExp(pat, "g" + (a.includes("--i") ? "i" : ""))) || []).length;
console.log(`-- ${total} match(es)${total > n ? `, first ${n} shown` : ''}; ${(raw.length / 1e6).toFixed(1)} MB file, ${(html.length / 1e3).toFixed(0)} kB without images`);
